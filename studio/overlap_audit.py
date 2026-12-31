"""Read-only fold acceptance on explicitly registered multi-pose tracks."""

from morpheion_core import json_io as json
from pathlib import Path
import numpy as np
from morpheion_core.core import check
from joint_sections import axis_pair, axes, load, number, validate, vector
from overlap_guard import Regions
from overlap_motion import Mechanics, Motion
from storage import sha

MODES = ("待判断", "刚性", "留隙", "搭盖")
COMPARE = {"过渡宽差mm", "折返量差mm", "弦高损失mm", "交点差mm", "峰位差mm", "厚度保留差"}
LIMITS = COMPARE | {
    "区外最小面比",
    "区外最大折角度",
    "最长主伸缩",
    "厚度保留下限",
    "刚性误差mm",
    "最小间距mm",
}


def plan(cfg):
    """Check intent and units before evaluating a surface or offering a repair."""
    validate(cfg)
    allowed = {
        "名称",
        "姿势",
        "样本",
        "取向",
        "静止内向",
        "横向",
        "纵向",
        "半径mm",
        "首段归一mm",
        "偏移mm",
        "站位mm",
        "内褶框mm",
        "起始姿势",
        "运动方式",
        "参照",
        "驱动角度",
        "角差容许度",
        "分区",
        "弦半跨mm",
        "测厚站mm",
        "测厚跨界mm",
        "限值",
        "判形姿势",
        "判形偏移mm",
        "应搭盖",
    }
    check(set(cfg) <= allowed, "未知关节检查字段 " + str(sorted(set(cfg) - allowed)))
    names = cfg["姿势"]
    tags = [v["名"] for v in cfg["样本"]]
    mode = cfg.get("运动方式", "待判断")
    check(mode in MODES, "运动方式须为待判断、刚性、留隙或搭盖")
    ref = cfg.get("参照")
    check(ref is None or (ref in tags and len(tags) > 1), "参照必须为所列样本之一，并提供待测样本")
    check(len(names) >= 2, "至少给出基准和一个动作")
    for item in cfg["样本"]:
        check(set(item) <= {"名", "数据", "时刻", "分区", "静止内向"}, "未知样本字段")
    x = cfg["站位mm"]
    check(
        len(x) >= 5 and len(x) % 2 and x[len(x) // 2] == 0.0 and np.allclose(x, -np.asarray(x)[::-1]),
        "站位应以 0 为中心对称分布",
    )
    check(
        number(cfg.get("弦半跨mm")) and 0 < cfg["弦半跨mm"] < cfg["半径mm"],
        "需要正的弦半跨mm，且小于半径",
    )
    if "驱动角度" in cfg:
        a = cfg["驱动角度"]
        check(
            isinstance(a, list)
            and len(a) == len(names)
            and all(number(d) and 0 <= d < 179 for d in a)
            and a[0] == 0,
            "驱动角度应逐姿指定，从 0 度开始，范围小于 179 度",
        )
    tol = cfg.get("角差容许度", 0.25)
    check(number(tol) and 0 <= tol < 90, "角差容许度无效")
    for key, all_values, default in (
        ("判形偏移mm", cfg["偏移mm"], cfg["偏移mm"]),
        ("判形姿势", names[1:], names[1:]),
        ("应搭盖", names[1:], None),
    ):
        if key not in cfg and default is None:
            continue
        subset = cfg.get(key, default)
        check(
            isinstance(subset, list)
            and subset
            and len(set(subset)) == len(subset)
            and all(v in all_values and not isinstance(v, bool) for v in subset),
            key + "须指定有效、非重复的测项",
        )
    rules = cfg.get("限值", {})
    check(
        type(rules) is dict
        and set(rules) <= LIMITS
        and all(number(x) and x >= 0 for x in rules.values()),
        "未知限值或限值无效",
    )
    thick = cfg.get("测厚站mm", [])
    check(
        isinstance(thick, list)
        and len(thick) <= 64
        and all(number(s) and 0 < abs(s) < cfg["半径mm"] for s in thick)
        and len(set(thick)) == len(thick),
        "测厚站mm 必须非零且位于半径内",
    )
    cross = cfg.get("测厚跨界mm", 0.0)
    check(number(cross) and 0 <= cross < cfg["半径mm"], "测厚跨界mm 无效")
    check(not ({"厚度保留差", "厚度保留下限"} & rules.keys()) or thick, "检查厚度须给测厚站mm")
    check(not COMPARE.intersection(rules) or ref is not None, "运动差值限值需要参照")
    if mode == "搭盖":
        check(
            "内褶框mm" in cfg and (ref or "应搭盖" in cfg), "搭盖需要内褶框mm，并给出参照或应搭盖姿势"
        )
    check("应搭盖" not in cfg or mode == "搭盖", "仅搭盖模式使用应搭盖")
    for k, m in [("最小间距mm", "留隙"), ("刚性误差mm", "刚性")]:
        check((k in rules) == (mode == m), m + "模式须独立指定" + k)
    if mode == "留隙":
        check(rules["最小间距mm"] > 0, "最小间距必须大于零")
    return mode


def basis(cfg, item, chain):
    if cfg["取向"] == "固定":
        return axes(cfg, chain)
    a, b = map(vector, np.diff(chain, axis=0))
    angle = float(np.degrees(np.arccos(np.clip(a @ b, -1, 1))))
    if angle >= 1.0:
        return axes(cfg, chain)
    guide = item.get("静止内向", cfg.get("静止内向"))
    check(guide is not None, "接近伸直时请给静止内向，或先按半角坐标配准后用固定面")
    axis = vector(a + b)
    direction = vector(guide)
    return angle, axis_pair(axis, direction - axis * (direction @ axis))


def chain_angles(chain):
    bones = np.diff(chain, axis=1)
    check((np.linalg.norm(bones[:, :, 1:], axis=2) > 1.0e-8).all(), "骨段不能垂直于弯曲平面")
    angles = np.rad2deg(np.arctan2(bones[:, :, 2], bones[:, :, 1]))
    check((abs(angles) < 90.0).all(), "横向必须从近端指向远端并随半角转动")
    return angles


def rigid_error(rest, p, phase, seam):
    expected = rest.copy()
    for k, theta in enumerate(np.radians(phase)):
        idx = (rest[:, 1] > seam) == bool(k)
        check(idx.any(), "刚性模式需要折线两侧都有点")
        c, s = np.cos(theta), np.sin(theta)
        expected[idx, 1:] = rest[idx, 1:] @ np.array([[c, s], [-s, c]])
    return float(np.linalg.norm(p - expected, axis=1).max())


def measure(cfg, item, root, mode):
    path = root / item["数据"]
    check(path.is_file() and path.suffix.lower() == ".npz", "请显式指定 NPZ 轨迹")
    original = sha(path)
    v, tri, j = load(path, len(cfg["姿势"]))
    check(np.all(tri == tri[0]), "同一样本须保持点序与三角表，不可在动作中更换拓扑")
    f = tri[0].astype(np.int64, copy=False)
    length = float(np.linalg.norm(j[0, 1] - j[0, 0]))
    check(length > 1.0e-8, "首段长度无效")
    scale = cfg.get("首段归一mm", length) / length
    registered = [basis(cfg, item, row) for row in j]
    frames = np.array([r for _, r in registered])
    p = (v - j[:, 1:2]) @ frames * scale
    chains = (j - j[:, 1:2]) @ frames * scale
    bone = chain_angles(chains)
    phase = bone - bone[0]
    driven = phase[:, 1] - phase[:, 0]
    tol = cfg.get("角差容许度", 0.25)
    check(np.max(abs(phase.mean(1))) <= tol + 1.0e-6, "关节未按半角对齐，检查取向或静止内向")
    if "驱动角度" in cfg:
        check(
            np.max(abs(driven - cfg["驱动角度"])) <= tol + 1.0e-6,
            "驱动角度与骨链不符，请核对姿势顺序、弯向及角度",
        )
        driven = np.array(cfg["驱动角度"], float)
    check(driven.min() >= -1.0e-6 and driven.max() < 179, "基准应为伸直姿，屈曲朝向内侧")
    driven = np.maximum(driven, 0.0)
    check(driven.max() > 1.0e-5 or mode == "待判断", "无有效屈曲动作")
    ref = item["名"] == cfg.get("参照")
    with np.load(path, allow_pickle=False) as data:
        times = data["time"] if "time" in data else None
        if times is not None:
            check(
                times.shape == (len(p),) and times.dtype.kind in "iuf" and np.isfinite(times).all(),
                "时刻无效",
            )
            times = times.tolist()
        check("时刻" not in item or item["时刻"] == times, "输入时刻不符")
        zones = item.get("分区", {} if ref else cfg.get("分区", {}))
        guard = Regions(zones, data, p[0], f, mode, ref)
    check(original == sha(path), "读取过程中轨迹已变动")
    metric = Motion(p[0], f, cfg)
    mechanics = Mechanics(p[0], f, guard)
    rows = []
    for i, name in enumerate(cfg["姿势"]):
        row = dict(
            姿势=name,
            折转度=registered[i][0],
            屈曲度=float(driven[i]),
            接触=guard.inspect(p[i], cfg["半径mm"], cfg.get("内褶框mm")),
            材料=mechanics.read(p[i]),
            **metric.read(p[i], chains[i], driven[i]),
        )
        if mode == "刚性" and not ref:
            row["刚性误差mm"] = rigid_error(p[0], p[i], phase[i], guard.seam)
        for k, sec in enumerate(row["随骨截面"]):
            initial = (rows[0] if rows else row)["随骨截面"][k]["厚度mm"]
            sec["厚度保留比"] = (
                sec["厚度mm"] / initial if sec["厚度mm"] is not None and initial else None
            )
        rows.append(row)
    crossed = [r for r in rows if r["接触"]["面对"]["褶内"]]
    return dict(
        名=item["名"],
        摘要=original,
        倍率=scale,
        时刻=times,
        逐姿=rows,
        首次搭盖度=crossed[0]["屈曲度"] if crossed else None,
    ), (p, f, chains)


def distance(a, b):
    if len(a) != len(b):
        return None
    if not a:
        return 0.0
    d = np.linalg.norm(np.array(a)[:, None] - np.array(b)[None], axis=2)
    return float(max(d.min(0).max(), d.min(1).max()))


def judge(cfg, sample, ref, mode):
    rules = cfg.get("限值", {})
    errors = []
    missing = []
    frames = cfg.get("判形姿势", cfg["姿势"][1:])
    offsets = cfg.get("判形偏移mm", cfg["偏移mm"])

    def event(k, reason, point=None):
        return dict(姿势=row["姿势"], 项目=k, 原因=reason, 位置mm=point)

    def test(k, val, reason, point=None, low=False):
        if k not in rules:
            return
        if val is None:
            missing.append(event(k, "缺测", point))
        elif val < rules[k] if low else val > rules[k]:
            errors.append(dict(**event(k, reason, point), 实测=val, 限值=rules[k]))

    for i, row in enumerate(sample["逐姿"]):
        base = ref["逐姿"][i] if ref is not None else None
        if base:
            check(
                abs(row["屈曲度"] - base["屈曲度"]) <= cfg.get("角差容许度", 0.25) + 1.0e-6,
                "参照与待测的屈曲角没有对齐",
            )
        contact = row["接触"]["面对"]
        for key in ("禁穿", "外露"):
            if contact[key]:
                errors.append(
                    dict(
                        **event(key, "外露区相穿" if key == "外露" else "禁穿或同侧相穿"),
                        面对=contact[key],
                    )
                )
        if mode == "搭盖":
            needed = (
                row["姿势"] in cfg["应搭盖"] if "应搭盖" in cfg else base["接触"]["面对"]["褶内"] > 0
            )
            if needed != bool(contact["褶内"]):
                errors.append(event("褶内", "应搭盖却未搭盖" if needed else "非搭盖姿势出现穿入"))
        if mode == "留隙":
            test("最小间距mm", row["接触"]["间隙"]["间距mm"], "间距不足", low=True)
        if mode == "刚性":
            test("刚性误差mm", row["刚性误差mm"], "刚性段变形")
        test("最长主伸缩", row["材料"]["最长主伸缩"], "过度拉长")
        test("区外最大折角度", row["材料"]["区外最大折角度"], "褶外尖折")
        test("区外最小面比", row["材料"]["区外最小面比"], "褶外压缩", low=True)
        for k, sec in enumerate(row["随骨截面"]):
            actual = sec["厚度保留比"]
            if row["姿势"] in frames:
                test("厚度保留下限", actual, "截面塌陷", sec["轴位mm"], True)
            if base:
                expected = base["随骨截面"][k]["厚度保留比"]
                delta = actual - expected if expected is not None and actual is not None else None
                sec["保留比差"] = delta
                if row["姿势"] in frames:
                    test(
                        "厚度保留差", None if delta is None else abs(delta), "厚度偏离", sec["轴位mm"]
                    )
        if not base:
            continue
        for now, prior in zip(row["各刀"], base["各刀"], strict=True):
            off = now["偏移mm"]
            use = row["姿势"] in frames and off in offsets
            diff = now["相对参照"] = {}
            for key in ("外弧峰位mm", "外弧弦高mm", "单层厚度mm"):
                x, y = now[key], prior[key]
                diff[key] = x - y if x is not None and y is not None else None
            for side in ("外侧", "内侧"):
                for key in ("过渡宽mm", "折返量mm", "中央轴位mm"):
                    x, y = (r[side][key] if r[side] else None for r in (now, prior))
                    diff[side + key] = x - y if x is not None and y is not None else None
            diff["交点差mm"] = distance(now["交点mm"], prior["交点mm"])
            if not use:
                continue
            for side in ("外侧", "内侧"):
                d = diff[side + "过渡宽mm"]
                test(
                    "过渡宽差mm",
                    abs(d) if d is not None else None,
                    side + ("过渡过宽" if d is not None and d > 0 else "过渡过窄"),
                    off,
                )
            for rule, key, reason in (
                ("折返量差mm", "内侧折返量mm", "内褶折返异常"),
                ("峰位差mm", "外弧峰位mm", "外弧峰位偏移"),
            ):
                d = diff[key]
                test(rule, abs(d) if d is not None else None, reason, off)
            d = diff["外弧弦高mm"]
            test("弦高损失mm", -d if d is not None else None, "外弧过平", off)
            if diff["交点差mm"] is None:
                if "交点差mm" in rules:
                    errors.append(event("交点差mm", "剖面交点数量不同", off))
            else:
                test("交点差mm", diff["交点差mm"], "交点轨迹偏移", off)
    ok = not errors and not missing
    sample.update(通过=None if mode == "待判断" else ok, 异常=errors, 缺测=missing)


def audit(cfg, root):
    mode = plan(cfg)
    source = []
    raw = []
    for item in cfg["样本"]:
        row, mesh = measure(cfg, item, root, mode)
        source.append(row)
        raw.append(mesh)
    ref = next((s for s in source if s["名"] == cfg.get("参照")), None)
    if mode == "搭盖" and "应搭盖" not in cfg:
        check(
            ref is not None
            and ref["首次搭盖度"] is not None
            and not ref["逐姿"][0]["接触"]["面对"]["褶内"],
            "参照须从分离到搭盖，或显式列出应搭盖姿势",
        )
    for s in source:
        if ref is not None and ref["时刻"] is not None and s["时刻"] is not None:
            check(s["时刻"] == ref["时刻"], "参照与待测时刻没有对齐")
        if s is not ref:
            judge(cfg, s, ref, mode)
    status = None if mode == "待判断" else all(s["通过"] for s in source if s is not ref)
    out = dict(
        名称=cfg["名称"],
        起始姿势=cfg.get("起始姿势"),
        运动方式=mode,
        参照=cfg.get("参照"),
        通过=status,
        样本=source,
        限值=cfg.get("限值", {}),
        边界="仅核对所列姿势、材料区和限值。共面重合、相切及连续时间不计为严格穿入。外露区按指定材料标记，观感需复看。",
    )
    return out, raw


def summary(data):
    out = {k: v for k, v in data.items() if k != "样本"}
    out["样本"] = []
    for sample in data["样本"]:
        zones = [row["接触"]["面对"] for row in sample["逐姿"]]
        result = dict(
            名=sample["名"],
            首次搭盖度=sample["首次搭盖度"],
            逐姿峰数={k: max(row[k] for row in zones) for k in zones[0]},
        )
        if "通过" in sample:
            result.update(
                通过=sample["通过"],
                异常数=len(sample["异常"]),
                缺测数=len(sample["缺测"]),
                问题=list(dict.fromkeys(m["原因"] for m in sample["异常"])),
                缺测项目=sorted({m["项目"] for m in sample["缺测"]}),
                首例=next(iter(sample["异常"] + sample["缺测"]), None),
            )
        out["样本"].append(result)
    return out


def advise(report):
    from diagnosis import diagnose

    step = diagnose([report])["步骤"][0]
    return {
        "verify": "保留当前驱动，复看侧面和后外侧、邻件及未采样角度。",
        "mode": "仅诊断。按设计及同角度参照指定刚性、留隙或搭盖，未授权任何穿入。",
        "flex": "先比较权重过渡带、折线方向与 flex 滚滑，再验内褶交点。暂停重复补形。",
    }.get(step["规则"], step["理由"])


def command(args, verbose=False, *, preflight=False):
    check(len(args) in ((1,) if preflight else (1, 2)), "overlap --audit recipe.json [output-dir]")
    path = Path(args[0]).resolve()
    target = Path(args[1]).absolute() if len(args) > 1 else None
    if target is not None:
        check(
            target.parent.is_dir() and not target.exists() and not target.is_symlink(),
            "输出须为新目录",
        )
    stamp = sha(path)
    cfg = json.loads(path.read_text())
    result, tracks = audit(cfg, path.parent)
    check(sha(path) == stamp, "核对中配方发生变化")
    result.update(配方摘要=stamp, 下一步=advise(result))
    if preflight:
        result["预检"] = "只读判别，未运行补形求解或回装。"
    if target is not None:
        from overlap_report import write

        write(target, cfg, result, tracks)
        result.update(目录=str(target))
    return (result if verbose else summary(result)), (2 if result["通过"] is False else 0)
