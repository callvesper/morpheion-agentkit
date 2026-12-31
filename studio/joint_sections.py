"""同一关节中心的多姿态剖面，对不同拓扑使用相同的毫米坐标和测站。"""

from pathlib import Path
from morpheion_core import json_io as json
import tempfile
import numpy as np

from morpheion_core.core import check
from morpheion_core.sections import paired_spans
from storage import sha, canonical
from overlap_section import cuts, ray_distances
from joint_charts import panel, viewer


def number(x):
    return type(x) in (int, float) and np.isfinite(x)


def vector(v):
    a = np.asarray(v, float)
    n = np.linalg.norm(a)
    check(a.shape == (3,) and np.isfinite(n) and n > 1.0e-8, "零长或无效的方向")
    return a / n


def label(value, limit=16):
    check(
        isinstance(value, str)
        and value.strip()
        and len(value) <= limit
        and value.isprintable(),
        f"名称应为 1 至 {limit} 个可打印字符",
    )
    return value


def axis_pair(x, y):
    x, y = vector(x), vector(y)
    check(abs(x @ y) < 1.0e-5, "横向、纵向须正交")
    return np.column_stack([np.cross(x, y), x, y])


def axes(config, j):
    p, h, d = j
    u, v = vector(h - p), vector(d - h)
    angle = float(np.degrees(np.arccos(np.clip(u @ v, -1, 1))))
    if config["取向"] == "屈曲":
        # 上轴朝内，接近伸直或对折时这两个向量之一不再稳定。
        check(1 <= angle <= 179, "屈曲面方向不稳定，请在配方中指定固定横纵向")
        basis = axis_pair(u + v, v - u)
    else:
        basis = axis_pair(config["横向"], config["纵向"])
    return angle, basis


def validate(cfg):
    label(cfg["名称"])
    names = cfg["姿势"]
    check(
        isinstance(names, list)
        and 1 <= len(names) <= 256
        and len(set(map(label, names))) == len(names),
        "需要 1 至 256 个不同姿势名",
    )
    check(cfg.get("起始姿势", names[0]) in names, "起始姿势不在姿势表")
    check(cfg["取向"] in ("屈曲", "固定"), "取向须为屈曲或固定")
    if cfg["取向"] == "固定":
        axis_pair(cfg["横向"], cfg["纵向"])
    else:
        check("横向" not in cfg and "纵向" not in cfg, "屈曲模式自动定轴")
    angles = cfg.get("横轴转角度", [0])
    check(isinstance(angles, list) and 1 <= len(angles) * len(names) <= 256
          and all(number(a) and -180 <= a < 180 for a in angles)
          and len(set(angles)) == len(angles), "横轴转角须在 [-180,180) 度内且不重复，姿势与角度组合共 1 至 256 组")
    people = cfg["样本"]
    check(isinstance(people, list) and 1 <= len(people) <= 6, "需要 1 至 6 份样本")
    titles = [label(s["名"], 11) for s in people]
    check(len(set(titles)) == len(titles), "样本重名")
    for s in people:
        check(isinstance(s["数据"], str) and s["数据"], "缺少数据文件")
        if "时刻" in s:
            check(
                isinstance(s["时刻"], list)
                and len(s["时刻"]) == len(names)
                and all(number(t) for t in s["时刻"]),
                "样本时刻须逐姿指定",
            )
    r = cfg["半径mm"]
    check(number(r) and r > 0, "半径须为正")
    if "首段归一mm" in cfg:
        k = cfg["首段归一mm"]
        check(number(k) and k > 0, "归一长度须为正")
    for key, limit in [("偏移mm", 11), ("站位mm", 250)]:
        a = cfg[key]
        check(
            isinstance(a, list)
            and 1 <= len(a) <= limit
            and all(number(x) and abs(x) < r for x in a)
            and all(x < y for x, y in zip(a, a[1:])),
            key + " 须在半径内严格递增",
        )
    if "内褶框mm" in cfg:
        q = cfg["内褶框mm"]
        check(
            isinstance(q, list)
            and len(q) == 4
            and all(number(x) and abs(x) <= r for x in q)
            and q[0] < q[1]
            and q[2] < q[3],
            "内褶框须为横向下限、上限和纵向下限、上限",
        )
    return cfg


def load(path, n):
    with np.load(path, allow_pickle=False) as a:
        v, f, j = (a[k] for k in ("v", "f", "j"))
    check(
        v.ndim == 3
        and v.shape[0] == n
        and v.shape[2] == 3
        and v.shape[1] >= 3
        and j.shape == (n, 3, 3),
        "点、姿势、关节中心数量不符",
    )
    check(
        all(z.dtype.kind in "fiu" and np.isfinite(z).all() for z in (v, j)),
        "点位或关节非有限实数",
    )
    check(
        f.ndim in (2, 3)
        and (f.ndim == 2 or f.shape[0] == n)
        and f.shape[-1] == 3
        and f.size
        and f.dtype.kind in "iu"
        and f.min() >= 0
        and f.max() < v.shape[1]
        and (f != np.roll(f, 1, axis=-1)).all(),
        "三角面索引无效",
    )
    if f.ndim == 2:
        f = np.broadcast_to(f, (n, *f.shape))
    return v.astype(float, copy=False), f, j.astype(float, copy=False)


def curvature(x, y):
    """带符号偏离量，突出取正。缺测和端点永不外插。"""
    records = []
    for i in range(1, len(x) - 1):
        a, b, c = y[i - 1 : i + 2]
        if a is None or b is None or c is None:
            continue
        l, r = x[i] - x[i - 1], x[i + 1] - x[i]
        records.append(
            dict(
                站位mm=x[i],
                弦偏mm=b - (r * a + l * c) / (l + r),
                转折度=float(np.degrees(np.arctan2(b - a, l) - np.arctan2(c - b, r))),
            )
        )
    return records


def measure(lines, pts, cfg, off, *, segments=False):
    stations = cfg["站位mm"]
    q = cfg.get("内褶框mm")
    inside = None if q is None else sum(q[0] <= x <= q[1] and q[2] <= y <= q[3] for x, y in pts)
    row = dict(
        偏移mm=off,
        线段数=len(lines),
        交点mm=pts,
        框内=inside,
        框外=None if q is None else len(pts) - inside,
    )
    for k in ["上", "下"]:
        d, unambiguous, more = [], [], []
        for s in stations:
            hits = np.sort(ray_distances(lines, off, cfg["半径mm"], k, s))
            values = hits[np.r_[np.diff(hits) > 1.0e-5, True]].tolist() if len(hits) else []
            d.append(values[-1] if values else None)
            unambiguous.append(values[0] if len(values) == 1 else None)
            if len(values) > 1:
                more.append(dict(站位mm=s, 各层mm=values))
        row[k] = dict(
            距离mm=d,
            单层mm=unambiguous,
            多层=more,
            缺测=d.count(None),
            相邻三站=curvature(stations, unambiguous),
        )
    row["沿段"] = paired_spans(stations, row["上"]["单层mm"], row["下"]["单层mm"], segments=segments)
    return row


def peaks(rows, index):
    """Index the worst measured reversal without mixing objects or sides."""
    cuts = [(i, j, sec["沿段"]) for i, row in enumerate(rows)
            for j, sec in enumerate(row["样本"][index]["各刀"])]
    out = {}
    for side in ("上", "下", "中线", "厚度"):
        found = [(i, j, m[side]["反弯度"]) for i, j, m in cuts
                 if m[side] is not None and m[side]["反弯度"] is not None]
        peak = None
        if found:
            i, j, angle = max(found, key=lambda x: x[2])
            peak = dict(姿势序=i, 刀序=j, 反弯度=angle)
        out[side] = dict(有效=len(found), 总计=len(cuts), 峰值=peak)
    return out


def matched(rows, sources, stations):
    """Compare the same segment, not maxima that may have moved to a different cut."""
    if len(sources) < 2 or len(stations) < 4:
        return
    cuts = [(i, j) for i, row in enumerate(rows) for j in range(len(row["样本"][0]["各刀"]))]
    for side in ("上", "下", "中线", "厚度"):
        records = []
        for index in range(len(sources)):
            raw = {}
            for i, j in cuts:
                span = rows[i]["样本"][index]["各刀"][j]["沿段"][side]
                if span is not None:
                    raw[i, j] = span.pop("逐段反弯度")
            records.append(raw)
        for target, now in enumerate(records):
            summary = sources[target]["反弯汇总"][side]
            summary["同段对照"] = [
                None if ref == target else differences(before, now, stations)
                for ref, before in enumerate(records)
            ]


def differences(before, now, stations):
    both = [k for k in before if k in now]
    lost = [k for k in before if k not in now]
    result = dict(可比=len(both), 新增缺测=len(lost), 恢复=len(now)-len(both),
                  首处缺测=None, 最大增加=None, 最大减少=None)
    if lost:
        result["首处缺测"] = dict(姿势序=lost[0][0], 刀序=lost[0][1])
    if not both:
        return result
    a = np.stack([before[k] for k in both])
    b = np.stack([now[k] for k in both])
    delta = b - a
    for key, op, sign in (("最大增加", np.argmax, 1), ("最大减少", np.argmin, -1)):
        k, t = np.unravel_index(op(delta), delta.shape)
        if delta[k, t] * sign > 1.e-8:
            i, j = both[k]
            result[key] = dict(姿势序=i, 刀序=j, 区间mm=stations[t:t+2],
                               原度=float(a[k,t]), 现度=float(b[k,t]), 差度=float(delta[k,t]))
    return result


def read(cfg, folder):
    names = cfg["姿势"]
    plan = [(i, a) for i in range(len(names)) for a in cfg.get("横轴转角度", [0])]
    rows = [dict(姿势=names[i], 样本=[]) for i, _ in plan]
    if "横轴转角度" in cfg:
        for row, (i, a) in zip(rows, plan):
            row.update(输入姿势序=i, 横轴转角度=a, 姿势=f"{names[i]} · {a}°")
    sources = []
    raw = [[] for _ in rows]
    for s in cfg["样本"]:
        path = folder / s["数据"]
        check(path.is_file() and path.suffix.lower() == ".npz", "请显式指定 NPZ 文件")
        source = sha(path)
        v, f, j = load(path, len(names))
        with np.load(path, allow_pickle=False) as data:
            time = data["time"] if "time" in data else None
        if time is not None:
            check(
                time.shape == (len(names),)
                and time.dtype.kind in "fiu"
                and np.isfinite(time).all(),
                "轨迹时刻数量或数值无效",
            )
            time = time.tolist()
        if "时刻" in s:
            check(time == s["时刻"], "轨迹时刻与姿势顺序不一致")
        check(source == sha(path), "读取时输入发生变化")
        length = float(np.linalg.norm(j[0, 1] - j[0, 0]))
        check(length > 1e-8, "首段长度无效")
        scale = cfg.get("首段归一mm", length) / length
        sources.append(
            dict(
                名=s["名"],
                摘要=source,
                时刻=time,
                # Reject duplicated geometry under two pose names. A rigid
                # transform may still be distinct, so this is only coverage.
                has_distinct_frames=any(not np.array_equal(frame, v[0]) for frame in v[1:]),
                原首段mm=length,
                倍率=scale,
                点数=v.shape[1],
                面数=f.shape[1],
            )
        )
        for i, (source_index, spin) in enumerate(plan):
            p, tri, chain = v[source_index], f[source_index], j[source_index]
            angle, basis = axes(cfg, chain)
            if spin:
                # Columns are normal, horizontal, vertical. Positive spin turns vertical toward normal.
                t = np.radians(spin)
                c, sn = np.cos(t), np.sin(t)
                basis = basis @ np.array([[c, 0, sn], [0, 1, 0], [-sn, 0, c]])
            section = cuts(
                (p - chain[1]) * scale,
                tri,
                dict(半径=cfg["半径mm"], 偏移=cfg["偏移mm"]),
                (np.zeros(3), np.eye(3), basis),
            )
            report = dict(
                名=s["名"],
                折转度=angle,
                原中心mm=chain[1].tolist(),
                法横纵轴=basis.T.tolist(),
                各刀=[
                    measure(lines, points, cfg, k, segments=len(cfg["样本"]) > 1)
                    for (lines, points), k in zip(section, cfg["偏移mm"], strict=True)
                ],
            )
            rows[i]["样本"].append(report)
            raw[i].append(section)
    for row in rows:
        group = row["样本"]
        row["折转极差度"] = float(np.ptp([s["折转度"] for s in group]))
        for s in group[1:]:
            for sec, first in zip(s["各刀"], group[0]["各刀"], strict=True):
                for side in ["上", "下"]:
                    sec[side]["相对首列mm"] = [
                        None if a is None or b is None else a - b
                        for a, b in zip(sec[side]["单层mm"], first[side]["单层mm"], strict=True)
                    ]
    for i, source in enumerate(sources):
        source["反弯汇总"] = peaks(rows, i)
    matched(rows, sources, cfg["站位mm"])
    return dict(
        设置={k: v for k, v in cfg.items() if k != "样本"}, 来源=sources, 逐姿=rows
    ), raw


def run(recipe, out):
    check(
        recipe.is_file() and out.parent.is_dir() and not out.exists() and not out.is_symlink(),
        "配方须存在，输出须为新目录",
    )
    digest = sha(recipe)
    cfg = validate(json.loads(recipe.read_text()))
    check(digest == sha(recipe), "读取时配方发生变化")
    report, raw = read(cfg, recipe.parent)
    report["配方摘要"] = digest
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        root = Path(tmp)
        files = {}
        for i, (row, data) in enumerate(zip(report["逐姿"], raw, strict=True), 1):
            target = root / f"section-{i:03}.svg"
            target.write_text(panel(cfg, row, data))
            files[target.name] = sha(target)
            row["图"] = target.name
        page = root / "index.html"
        page.write_text(viewer(report, raw))
        files[page.name] = sha(page)
        (root / "sections.json").write_text(canonical(report) + "\n")
        (root / "STATIC_ACCEPTANCE_STATUS.json").write_text(
            canonical(dict(pixel_provenance="FITTED", 逐图=files, 配方=digest)) + "\n"
        )
        check(not out.exists() and not out.is_symlink(), "输出已存在")
        root.rename(out)
    return report


def command(args, verbose):
    if args == ["帮助", "关节剖面"]:
        return dict(
            用法="关节剖面 recipe.json 新目录 | 关节剖面 --取轨 plan.json 新目录 | 关节剖面 --示例 新目录 | 关节剖面复验",
            取轨="方案给出装配、网格、骨架、骨链、时刻，可给场景、跟随骨、点组和权重下限。读求值网格，不保存源文件。",
            输入="每个样本显式指定毫米制 NPZ，v 为逐姿点位，f 为三角面，j 为逐姿三个关节点，中点居中。可指定横轴转角度数组，同姿势多方向复切。",
            对齐="屈曲面使用两段中分线，向上为内褶。固定面指定横纵向。可指定首段归一mm，保持各姿势同一倍率。",
            输出="同尺 SVG、逐站弦偏、沿段切线摆幅与反弯、中线和厚度。缺测或多层不跨站。交点需另验三维相交。",
        )
    if args[:2] == ["关节剖面", "--取轨"]:
        from joint_capture import capture

        check(len(args) == 4, "请查看 帮助 关节剖面")
        result = capture(Path(args[2]).resolve(), Path(args[3]).absolute())
        if not verbose:
            result.pop("位置")
        return result
    if args == ["关节剖面复验"]:
        from joint_test import verify

        return verify()
    check(len(args) == 3 and args[0] == "关节剖面", "请查看 帮助 关节剖面")
    dest = Path(args[2]).absolute()
    if args[1] == "--示例":
        from joint_test import sample

        return dict(配方=str(sample(dest)))
    result = run(Path(args[1]).resolve(), dest)
    if verbose:
        return dict(目录=str(dest), **result)
    rows = [s for r in result["逐姿"] for k in r["样本"] for s in k["各刀"]]
    return dict(
        目录=str(dest),
        姿势数=len(result["逐姿"]),
        样本数=len(result["来源"]),
        剖面数=len(rows),
        交点数=sum(len(s["交点mm"]) for s in rows),
        多层站数=sum(len(s[k]["多层"]) for s in rows for k in ("上", "下")),
        缺测站数=sum(s[k]["缺测"] for s in rows for k in ["上", "下"]),
    )
