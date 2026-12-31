"""Cockpit frontend for body measurements, no scene or character defaults."""

from morpheion_core import json_io as json
from pathlib import Path
import numpy as np
from morpheion_core.body_scan import analyze, chain, compare, mesh_reader, normalized
from morpheion_core.core import check
from storage import canonical, sha


def load(path):
    cfg = json.loads(path.read_text("utf-8"))
    if "逐站" in cfg:
        return cfg
    out = {}
    if "骨名映射" in cfg:
        bone_path = path.parent / cfg["骨架文件"]
        bones = json.loads(bone_path.read_text("utf-8"))["骨"]
        heads = {b["名"]: b["头"] for b in bones}
        check(len(heads) == len(bones) and "关节" not in cfg, "重名骨或关节来源重复")
        cfg["关节"] = {
            s: {k: heads[v] for k, v in spec.items()}
            for s, spec in cfg["骨名映射"].items()
        }
        out["骨架摘要"] = sha(bone_path)
    if "关节" in cfg:
        check(cfg["关节"], "关节为空")
        out["骨段"] = {s: chain(p) for s, p in cfg["关节"].items()}
    if "数据" in cfg:
        source = path.parent / cfg["数据"]
        with np.load(source, allow_pickle=False) as data:
            f = data["f"]
            if "面组" in cfg:
                f = f[np.isin(data["group"], cfg["面组"])]
            read = mesh_reader(data["v"], f, cfg.get("中线", 0))
        out.update(analyze(read, cfg), 数据摘要=sha(source))
    check(out, "缺数据或关节")
    return dict(
        out,
        配方摘要=sha(path),
        单位=cfg.get("单位", "mm"),
        取样={
            k: cfg[k]
            for k in ("面组", "锚高", "中线", "站数", "范围", "高度")
            if k in cfg
        },
    )


def sample(scale=1):
    z = np.linspace(0, 100, 101)
    t = np.arange(40) * np.pi / 20
    w = 14 + 6 * np.cos((z - 20) * np.pi / 30)
    y = 12 + 4 * np.cos((z - 20) * np.pi / 30)
    v = np.stack(
        [
            w[:, None] * np.cos(t),
            y[:, None] * np.sin(t) + z[:, None] * 0.05,
            np.broadcast_to(z[:, None], (len(z), len(t))),
        ],
        axis=-1,
    )
    a = np.arange(4000)
    b = a // 40 * 40 + (a + 1) % 40
    f = np.vstack([np.stack(p, axis=1) for p in ((a, b, b + 40), (a, b + 40, a + 40))])
    return v.reshape(-1, 3) * scale, f


def overlay(reports):
    from html import escape

    series = [normalized(r) for r in reports]
    heights = [z for seq in series for z, p in seq if p]
    radius = max(abs(v) for seq in series for z, p in seq if p for v in p)
    scale = min(600 / max(0.01, max(heights) - min(heights)), 270 / max(radius, 0.01))
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="760" height="740" viewBox="0 0 760 740">',
        '<rect width="760" height="740" fill="#111e29"/>',
        '<g font-family="sans-serif" fill="#e4edf5"><text x="30" y="32" font-size="20">侧线对标 · 面向左 · 臀厚站宽归一</text>',
    ]
    for i, (seq, color) in enumerate(
        zip(series, ("#53daca", "#ffab65", "#c7a1ff", "#ef7796", "#98b9ff"))
    ):
        label = escape(
            reports[i].get("名称", "当前" if i == 0 else "参照" + str(i))[:8]
        )
        svg.append(f'<text x="{30 + i * 145}" y="60" fill="{color}">{label}</text>')
        for j in (0, 1):
            cmd, path = "M", []
            for z, p in seq:
                if p is None:
                    cmd = "M"
                    continue
                path.append(
                    f"{cmd}{380 + p[j] * scale:.2f},{85 + (max(heights) - z) * scale:.2f}"
                )
                cmd = "L"
            svg.append(
                f'<path fill="none" stroke="{color}" stroke-width="2" d="{" ".join(path)}"/>'
            )
        hip, waist = (reports[i]["标点"][k] for k in ("臀厚", "腰薄"))
        wy = 85 + (max(heights) - (waist["高"] - hip["高"]) / hip["宽"]) * scale
        if 70 <= wy <= 695:
            x0, x1 = [
                380 + (waist[k] - hip["中轴"]) / hip["宽"] * scale for k in ("前", "后")
            ]
            svg.append(
                f'<path d="M{x0},{wy}H{x1}" stroke="{color}" stroke-dasharray="5 5"/>'
            )
            for x in (x0, x1):
                svg.append(f'<circle cx="{x}" cy="{wy}" r="3.5" fill="{color}"/>')
    return "".join(
        svg
        + [
            '<text x="30" y="720">纵横等比 · 臀厚站前后中点对齐 · 虚线为最薄腰 · 缺测留空</text></g></svg>'
        ]
    )


def command(args, verbose):
    op = args[0]
    if op == "帮助":
        return dict(
            用法="扫截 / 比例 / 侧线 recipe.json [--明细] 或 对标 current.json reference.json [更多参照] [--明细]",
            躯干="侧线 --躯干 preset.json [--强度 骨盆 腰腹 胸廓]，输出放样可用的一笔截面变形，强度各为 0–1",
            上肢="侧线 --上肢 preset.json [--强度 前臂 肘部 上臂]，沿腕肩轴输出一笔，强度各为 0–1",
            下肢="侧线 --下肢 preset.json [--强度 小腿 膝部 大腿]，按侧输出一笔，强度各为 0–1",
            保存="追加 --输出 新目录。result.json。扫截 --示例 --输出 新目录 生成配方",
            格式="数据为 NPZ 的 v/f，可用 group 选面组。锚高按胸腰臀递减。详见measure.md",
        ), 0
    if op == "量形复验":
        from scan_test import run

        return run(), 0
    args = args[1:]
    if op == "侧线" and args and args[0] in ("--躯干", "--下肢", "--上肢"):
        from figure.figure_guide import guide, torso

        convert, zones = torso.PRESETS[args[0][2:]]
        check(len(args) == 2 or (len(args) == 6 and args[2] == "--强度"),
              f"侧线 {args[0]} preset.json [--强度 {' '.join(zones)}]")
        return convert(guide.read(args[1]), list(map(float, args[3:])) or [1, 1, 1]), 0
    dest = None
    if "--输出" in args:
        check(len(args) >= 3 and args[-2] == "--输出", "输出目录放最后")
        dest, args = Path(args[-1]), args[:-2]
        check(not dest.exists(), "请指定新目录")
    demo = args == ["--示例"]
    if demo:
        cfg = dict(数据="faces.npz", 锚高=[80, 50, 20])
        v, f = sample()
        reports = [analyze(mesh_reader(v, f), cfg)]
        if op == "对标":
            reports.append(analyze(mesh_reader(v * [1, 1.15, 1], f), cfg))
    else:
        check(
            2 <= len(args) <= 5 if op == "对标" else len(args) == 1, "请查看帮助 " + op
        )
        reports = [load(Path(p)) for p in args]
        for p, r in zip(args, reports):
            r.setdefault("名称", Path(p).stem)
    base = reports[0]
    if op == "对标":
        result = dict(
            对标=[
                dict(compare(base, r), 参照=r["名称"] if "名称" in r else "示例")
                for r in reports[1:]
            ]
        )
    else:
        check("逐站" in base or op == "比例", "缺少截面数据")
        if op == "比例":
            check("标点" in base or "骨段" in base, "比例需要锚高或关节")
        result = base
    if dest:
        dest.mkdir(parents=True)
        if demo:
            np.savez(dest / "faces.npz", v=v, f=f)
            (dest / "example.json").write_text(canonical(cfg))
        (dest / "result.json").write_text(canonical(result))
        if op == "对标":
            (dest / "profile.svg").write_text(overlay(reports))
            (dest / "STATIC_ACCEPTANCE_STATUS.json").write_text(
                canonical(dict(pixel_provenance="FITTED"))
            )
    if op == "对标":
        if not verbose:
            for d in result["对标"]:
                del d["差值"]
        return result, 0
    if not verbose and "逐站" in result:
        result = dict(result)
        rows = result.pop("逐站")
        result["站数"] = len(rows)
        if op == "侧线":
            result["曲率峰"] = {
                k: max(
                    (r for r in rows if k in r), key=lambda r: abs(r[k]), default=None
                )
                for k in ["前曲率", "后曲率"]
            }
    return result, 2 if ("比例" in base and not base["比例"]) or (
        "逐站" in base and any("宽" not in r for r in base["逐站"])
    ) else 0
