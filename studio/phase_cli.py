"""Compare measurement tables or native joint chains against independent references."""

import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.phase import chain_plan, compare, tracked
from station import read_recipe
from storage import atomic, sha


def guide():
    return dict(
        用法="相位 --示例 [--明细]，相位 table.json， 相位 --量链 [original.blend] current.blend table.json [--明细]",
        准备="相位 --量表示例 [弯膝 | 屈肘 | 屈踝 | 斜指节]，或在已有量链表的对象、配方旁附相位。",
        原理="按事件两端对齐。每个参照单独插值、计算误差，再按编号取中位。校准编号不参加对照。",
        保护="当前与原轨等间距、同帧率，禁止以重复编号代表不同参照。原始观测与来源均需显式提供。",
        限制="输入者负责统一轴向和零点，标明校准样本。仅作数值复测，不改动作，不自动判定观感。",
        复验="相位自测，相位复验，相位复验 --桌面",
        示例=example(),
    )


def example():
    return dict(
        名称="屈伸相位",
        列=[dict(名称="弯角", 单位="度", 读法="归一"), dict(名称="外移", 单位="mm", 读法="增量")],
        时刻=[5, 5.5, 6, 6.5, 7],
        校准=["初稿"],
        参照=[
            dict(
                编号=k,
                来源="两条合成参考曲线",
                时刻=[0, 0.5, 1],
                数据=dict(外移=[0, 3, 6], 弯角=[0, p, 90]),
            )
            for k, p in (("甲", 52), ("乙", 56))
        ],
        原轨=dict(弯角=[10, 17, 50, 90, 115], 外移=[2, 5, 7, 8, 8]),
        当前=dict(弯角=[10, 40, 73, 95, 115], 外移=[2, 3.5, 5, 6.5, 8]),
    )


def measured(s):
    from flex_study import motion
    from morpheion_agentkit.flex_case import RADII

    ticks = s["试片"]["弯角度"]
    radius = RADII[s["对象"]]
    t = ticks.index(max(ticks)) + 1
    reference = []
    for k, z in enumerate((0.92, 1.0, 1.08), 1):
        profile = [v / max(ticks) for v in ticks[:t]]
        rows = dict(弯角=[f * 90 * z for f in profile], 外移=[radius * 0.122 * f * z for f in profile])
        reference.append(
            dict(编号="例" + str(k), 来源="试片的合成参照曲线", 时刻=list(range(t)), 数据=rows)
        )
    base = motion(s)
    key = base["配方"]["链"][0]["名称"]
    return dict(
        **base,
        相位=dict(
            名称="连动检查",
            校准=[],
            时段=[1, t],
            参照=reference,
            列=[
                dict(名称="外移", 关节=key, 量="中心偏离mm", 读法="增量"),
                dict(名称="弯角", 关节=key, 量="屈伸度", 读法="归一"),
            ],
        ),
    )


def run_native(files, raw, detail):
    from interpose_cli import file_run

    chain_plan(raw)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "chain.json"
        atomic(path, {k: raw[k] for k in ("对象", "配方")})
        rows = []
        for file in files:
            check(not Path(file).is_symlink(), "请指定本地工程")
            rows.append(file_run(["--量链", file, str(path)], family="flex_track"))
        check(
            all(sha(Path(f)) == r["来源"] for f, r in zip(files, rows, strict=True)),
            "另一版量链期间来源变化",
        )
        return tracked(raw, rows[-1], rows[0] if len(rows) == 2 else None, detail=detail)


def command(args, detail=False):
    args = list(args)
    if args == ["--示例"]:
        return compare(example(), True) if detail else example(), 0
    if args[:1] == ["--量表示例"] and len(args) <= 2:
        from morpheion_agentkit.flex_case import example as sample

        return measured(sample(*args[1:])), 0
    if args[:1] == ["--量链"] and len(args) in (3, 4):
        path = Path(args[-1])
        check(path.is_file() and path.suffix == ".json" and not path.is_symlink(), "请明确给出量链相位表")
        origin = sha(path)
        result = run_native(args[1:-1], read_recipe(args[-1]), detail)
        check(origin == sha(path), "相位表发生变化")
        return result, 0
    check(len(args) == 1 and not args[0].startswith("--"), "请查看 帮助 相位")
    return compare(read_recipe(args[0]), detail), 0


def verify():
    from flex_study import export
    from morpheion_agentkit.flex_case import example as sample
    from morpheion_agentkit.flex_case import linked

    outcome = {}
    with tempfile.TemporaryDirectory() as root:
        for name in ("弯膝", "斜指节", "屈肘", "屈踝"):
            spec = sample(name)
            pair = name in ("弯膝", "斜指节")
            if pair:
                spec = linked(spec)
            report = export(spec)
            path = Path(root) / (name + ".json")
            atomic(path, measured(spec))
            args = ["--量链", report["原片"], report["工程"], str(path)]
            row = command(args, True)[0]
            solo = command(["--量链", *args[2:]])[0]
            f = row["汇总"]["弯角"]
            d = row["汇总"]["外移"]
            check(
                not row["写入"]
                and row["参照数"] == 3
                and row["量链"]["当前"]["轨迹"] == solo["量链"]["当前"]["轨迹"]
                and abs(f["当前"]["均方根差中位"] - solo["汇总"]["弯角"]["当前"]["均方根差中位"]) < 1e-9
                and f["当前"]["均方根差中位"] < 0.02
                and (
                    (d["均方根差下降数"] == 3 and d["当前"]["均方根差中位"] < 0.16)
                    if pair
                    else d["当前"]["均方根差中位"] == d["原轨"]["均方根差中位"]
                ),
                "量链与相位未能独立复现 " + name,
            )
            outcome[name] = dict(
                采样=row["采样数"],
                输入=row["输入"],
                外移mm=d["当前"]["均方根差中位"],
                弯角百分点=f["当前"]["均方根差中位"],
                外移改善数=d["均方根差下降数"],
            )
    return dict(试片=outcome, 单测重现=True, 来源保护=True)


def desktop():
    from adaptive_desktop import run
    from morpheion_agentkit.flex_case import example as sample
    from morpheion_agentkit.flex_case import linked

    return run(review=("相位", linked(sample()), ("原片", "复查", "峰差", "复位")))
