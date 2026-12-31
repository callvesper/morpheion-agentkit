"""Standalone CLI for optional anatomy tables. Blender is never imported."""

import argparse
from morpheion_core import json_io as json
from pathlib import Path
from .figure_guide import guide as g, spindle, torso

MODES = dict(
    upper="肩胸测量",
    foot="足踝测量",
    face="下半脸",
    torso="躯干",
    arms="上肢",
    legs="下肢",
    bridge="桥面",
    spindle="纺锤",
    list="分类",
    check="校验",
    query="查询",
    convert="换算",
    export="导出量形",
)
AXES = dict(style="风格", sex="性别", type="类型", region="部位")
VALUES = dict(
    anime="二次元游戏",
    realistic="写实",
    stylized="半写实",
    chibi="Q版",
    female="女性",
    male="男性",
    general="综合",
    girl="少女",
    woman="成年女性",
    boy="少年",
    man="成年男性",
    all=g.ALL,
    arms="上肢",
    legs="下肢",
    head="头部",
    face="下半脸",
    shoulders="肩髋",
    body="全身",
    torso="躯干",
    girth="围度",
    waist="腰胯外缘",
    hip="髋腿外缘",
    thigh="大腿宽度",
    gap="两腿间距",
    distance="腿轴间距",
    game_thigh="游戏大腿宽度",
    game_gap="游戏两腿间距",
    game_distance="游戏腿轴间距",
    hand="手部",
    foot="足部",
    front="髋前剖面",
)
METRICS = dict(
    height="身高",
    waist_width="腰宽",
    waist_height="腰高",
    leg="腿长",
    arm="臂长",
    shoulders="肩距",
    hips="髋距",
    hip_width="臀宽",
    thigh="大腿",
    calf="小腿",
    tibia="胫骨长",
    forefoot_width="前掌宽",
    midfoot_width="足腰宽",
    heel_width="足跟宽",
    sole_length="足底投影长",
    inner_arch="内弓高",
    arch_position="弓峰距趾尖",
    reach_26="后伸26.2°",
    reach_34="后伸34°",
    forearm="前臂",
    upper_arm="上臂",
    head="头高",
    eye_chin="眼颏高",
    seam_height="唇缝离颏高",
    upper_lower="上下唇后退量",
    lower_fold="下唇至唇下后退量",
    fold_chin="唇下至颏后退量",
    lower_chin="下唇至颏后退量",
    upper_chin="上唇至颏后退量",
    chest="胸围",
    waist="腰围",
    hip="臀围",
)
for key, digit in zip(("index", "middle", "ring", "little"), ("食指", "中指", "无名指", "小指")):
    for suffix, segment in zip(("length", "proximal", "middle", "distal"), ("骨长", "近节", "中节", "末节")):
        METRICS[f"{key}_{suffix}"] = digit + segment


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def run(args):
    if not args or args == ["--help"]:
        return dict(
            actions=list(MODES),
            foot="figure foot (--capture foot.json | --section foot.json --mesh track.npz) [--summary]",
            upper="figure upper (--capture DIR | --section anchors.json --mesh skin.npz) [--target-center-pct N] [--roof-window-pct LOW HIGH]",
            face="figure face --section face.json [--mesh skin.npz [--patches]] [--unit mm|cm|m]",
            preset="figure face --preset fields.json --mesh skin.npz [--points | --inside eye.npz]",
            patches="figure query --style anime --sex female --type general --region face --patches",
            values=VALUES,
            inputs=METRICS,
            example="figure convert --style anime --sex female --type general --region waist --input waist_width=160",
        )
    p = Parser(allow_abbrev=False, add_help=False)
    if args[0] == "foot":
        try:
            from .foot import run as measure_foot, summary
        except ImportError as exc:
            raise ValueError("足踝测量需 NumPy，请使用 studio/cli") from exc
        source = p.add_mutually_exclusive_group(required=True)
        source.add_argument("--section", type=Path)
        source.add_argument("--capture", type=Path)
        p.add_argument("--mesh", type=Path)
        p.add_argument("--summary", action="store_true")
        a = p.parse_args(args[1:])
        g.require(bool(a.mesh) == bool(a.section), "--mesh 仅与 --section 一起使用")
        report = measure_foot(a.section, a.mesh, a.capture)
        return summary(report) if a.summary else report
    if args[0] == "upper":
        try:
            from .upper import ROOF_WINDOW, measure
        except ImportError as exc:
            raise ValueError("肩胸测量需 NumPy，请使用 studio/cli") from exc
        source = p.add_mutually_exclusive_group(required=True)
        source.add_argument("--section", type=Path)
        source.add_argument("--capture", type=Path)
        p.add_argument("--mesh", type=Path)
        p.add_argument("--target-center-pct", type=float)
        p.add_argument("--roof-window-pct", nargs=2, type=float, default=ROOF_WINDOW)
        a = p.parse_args(args[1:])
        return measure(a.section, a.mesh, a.target_center_pct, a.capture, roof_window=a.roof_window_pct)
    if args[0] == "face":
        from .face import measure

        source = p.add_mutually_exclusive_group(required=True)
        source.add_argument("--section", type=Path)
        source.add_argument("--preset", type=Path)
        p.add_argument("--inside", type=Path)
        p.add_argument("--points", action="store_true")
        p.add_argument("--mesh", type=Path)
        p.add_argument("--patches", action="store_true")
        p.add_argument("--unit", choices=["mm", "cm", "m"], default="mm")
        a = p.parse_args(args[1:])
        if a.preset:
            from .face import preset

            g.require(not a.patches and a.unit == "mm", "开口预制只接收毫米网格")
            return preset(g.read(a.preset), a.mesh, a.inside, a.points)
        g.require(not a.inside and not a.points, "--inside 与 --points 只用于预制")
        return measure(g.read(a.section), a.mesh, a.unit, a.patches)
    p.add_argument("action", choices=MODES)
    p.add_argument("--params", dest="参数", type=Path, default=g.DEFAULT)
    for key in AXES:
        p.add_argument("--" + key, default="all" if key == "region" else None)
    p.add_argument("--unit", dest="单位", choices=["mm", "cm", "m"], default="mm")
    p.add_argument("--input", dest="输入", nargs="+", default=[])
    p.add_argument("--patches", action="store_true")
    p.add_argument("--section", dest="截面", type=Path)
    p.add_argument("--preset", dest="预制", type=Path)
    p.add_argument("--half-width", dest="半幅", type=float)
    p.add_argument("--strength", dest="强度", nargs=3, type=float)
    a = p.parse_args(args)
    a.操作 = MODES[a.action]
    for key, field in AXES.items():
        value = getattr(a, key)
        setattr(a, field, VALUES.get(value, value))
    if a.patches:
        g.require(a.操作 == "查询" and a.部位 == "下半脸" and a.参数 == g.DEFAULT,
                  "--patches 仅用于内置下半脸查询或网格实测")
    if a.操作 in torso.PRESETS:
        g.require(a.预制 and a.单位 == "mm", "需要毫米制 --preset")
        convert, _ = torso.PRESETS[a.操作]
        return convert(g.read(a.预制), a.强度 or [1, 1, 1])
    g.require(a.强度 is None, "强度仅供躯干、上肢和下肢使用")
    if a.操作 == "桥面":
        from figure_guide.bridge import Bridge

        g.require(a.预制 and a.半幅, "需要 --preset 与 --half-width")
        return Bridge(json.loads(a.预制.read_bytes(), object_pairs_hook=g.obj)).sample(a.半幅)
    if a.操作 == "纺锤":
        g.require(a.截面 and a.预制, "需要 --section 与 --preset")
        return spindle.apply(
            *(json.loads(path.read_bytes(), object_pairs_hook=g.obj) for path in [a.截面, a.预制])
        )
    d = g.load(a.参数)
    if a.操作 in ("分类", "校验"):
        return dict(
            名称=d["名称"],
            摘要=g.digest(d),
            风格=d["风格"],
            类型=d["类型"],
            部位=d["部位"],
            已有=[{**{k: r[k] for k in g.AXES}, "读数": len(r["比例"])} for r in d["数据"]],
            可输入={
                b: g.allowed({k: (v, None) for k, v in d["定义"].items() if v["部位"] == b})
                for b in d["部位"]
            },
        )
    g.require(all(getattr(a, x) for x in g.AXES), "请明确指定 --style --sex --type")
    g.require(bool(a.输入) == (a.操作 == "换算"), "只有换算需要 --输入")
    vals = {}
    for kv in a.输入:
        k, sep, v = kv.partition("=")
        k = METRICS.get(k, k)
        g.require(sep and k not in vals, "重复或错误的输入")
        vals[k] = float(v)
    r = g.calculate(d, a.风格, a.性别, a.类型, a.部位, vals, a.单位)
    if a.patches:
        ref = g.read(Path(__file__).with_name("face-patches.json"))
        r["双向曲面"] = ref if all(ref[k] == r[k] for k in g.AXES) else None
    return g.export_scan(r) if a.操作 == "导出量形" else r
