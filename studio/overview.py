"""Compact global scan for agents. Detailed profiles and charts are explicitly requested."""

from pathlib import Path

from morpheion_agentkit.depth import VIEWS
from morpheion_agentkit.routes import check


def options(args):
    result = {}
    for key, convert in (
        ("步距", float),
        ("上限", int),
        ("表情", str),
        ("帧", float),
        ("角差", float),
        ("接续差", float),
        ("曲率差", float),
        ("折边角", float),
        ("带角", float),
        ("半窗", int),
        ("遮挡", lambda x: x.split(",")),
        ("视图", lambda x: x.split(",")),
    ):
        flag = "--" + key
        if flag in args:
            i = args.index(flag)
            check(i + 1 < len(args), flag + " 缺少值")
            result[key] = convert(args[i + 1])
            del args[i : i + 2]
    for key in ("分区", "图", "剖面", "自交"):
        if "--" + key in args:
            args.remove("--" + key)
            result[key] = True
    return result


def brief(o):
    issues = []
    for item in o["问题区"]:
        k = item["主项"]
        issues.append(
            dict(
                编号=item["编号"],
                视图=item["视图"],
                位置mm=item["位置mm"],
                **{k: item[k] for k in ("材料点", "层", "遮挡", "另见") if k in item},
                范围mm=item["范围mm"],
                超限倍数=item["超限倍数"],
                **{k: item[k]},
            )
        )
    report = {
        k: o[k]
        for k in (
            "对象",
            "表情",
            "物体尺寸mm",
            "步距mm",
            "正轴半跨mm",
            "阈值",
            "可测面面积占全件",
            "多边形边统计",
            "自交",
            "点数",
            "三角面数",
            "开口边",
            "退化面数",
            "问题图",
            "图记录",
        )
        if k in o
    }
    if o.get("共边定位"):
        report["三角化共边"] = [
            {k: r[k] for k in ("位置mm", "三角面数", "类型", "重叠三角面") if k in r}
            for r in o["共边定位"]
        ]
    if "折边" in o:
        edges = o["折边"]
        report.update(
            折边=dict(
                可测边=edges["可测边"],
                夹角分位P50P95P99度=edges.get("夹角分位P50P95P99度"),
                范围内超角边=edges.get("范围内超角边"),
                短簇数=edges.get("短簇数"),
                候选=[
                    {
                        k: v
                        for k, v in item.items()
                        if k
                        in (
                            "编号",
                            "位置mm",
                            "峰边",
                            "夹角度",
                            "类型",
                            "首交视图",
                            "挡件外首交",
                            "两侧15视向",
                            "推荐视角度",
                        )
                    }
                    for item in edges["候选"]
                ],
            )
        )
    if "首交独立复核" in o:
        report["首交复核"] = o["首交独立复核"]
    report["连续带"] = [
        {
            k: v
            for k, v in item.items()
            if k
            in (
                "编号",
                "视图",
                "起止mm",
                "投影长度mm",
                "半跨mm",
                "窄跨复现",
                "沿带起伏",
                "斜率转角中位度",
                "扣基线起伏中位mm",
                "对侧同窗",
                "遮挡",
            )
        }
        for item in o.get("连续带", [])
    ]
    report.update(
        分视图命中可测超限={k: [v["命中点"], v["可测点"], v["超限点"]] for k, v in o["分视图"].items()},
        截面高宽深mm=[r[:3] for r in o["全件截面高宽深中心XYmm"]],
        问题区=issues,
        提示="各视图首交几何，超限是候选。缺覆盖不判，截面为全件外包宽深。",
    )
    zones = {k: v["分区"] for k, v in o["分视图"].items() if "分区" in v}
    if zones:
        report.update(分区=zones, 口径=o["口径"])
    if o.get("提示"):
        report["注意"] = o["提示"]
    return report


def scan_index(o):
    """A unit-labelled shortlist for agents. Details stay in the content-addressed station cache."""

    def xyz(p):
        return [None if x is None else round(x, 2) for x in p]

    def exposure(p):
        layer = p.get("遮挡")
        return round(layer["未挡"] / layer["采样"], 2) if layer else None

    def rnd(item, k):
        return round(item[k], 2) if k in item else None

    result = dict(
        对象=o["对象"],
        尺寸mm=xyz(o["物体尺寸mm"]),
        步距mm=o["步距mm"],
        可测面积比=o["可测面面积占全件"],
        阈值=o["阈值"],
        各向可测及超限={k: [v["可测点"], v["超限点"]] for k, v in o["分视图"].items()},
        高宽深mm=[xyz(r[:3]) for r in o["全件截面高宽深中心XYmm"]],
        开口边=o["开口边"],
        多边形多面共边=o.get("多边形边统计", {}).get("多面共边"),
        退化面=o["退化面数"],
        三角化多面共边=o["多面共边"],
        带列="编号 视图 长mm 转角度 对侧度 窄跨复现比 交替峰数 未挡比 中点mm",
        连续带=[
            [
                r["编号"],
                r["视图"],
                rnd(r, "投影长度mm"),
                rnd(r, "斜率转角中位度"),
                rnd(r.get("对侧同窗", {}), "斜率转角中位度"),
                rnd(r.get("窄跨复现", {}), "同向占比"),
                r.get("沿带起伏", {}).get("交替峰数"),
                exposure(r),
                xyz(r["中点mm"]),
            ]
            for r in o["连续带"]
        ],
        峰列="编号 视图 主项 超限倍数 未挡比 位置mm",
        问题区=[
            [r["编号"], r["视图"], r["主项"], rnd(r, "超限倍数"), exposure(r), xyz(r["位置mm"])]
            for r in o["问题区"]
        ],
        边列="编号 类型 夹角度 两侧首交方向数/15 中点mm",
        折边=[
            [
                r["编号"],
                r.get("类型"),
                rnd(r, "夹角度"),
                r["两侧15视向"].get("两侧首交", 0) if "两侧15视向" in r else None,
                xyz(r["位置mm"]),
            ]
            for r in o["折边"]["候选"]
        ],
        提示="仅列候选。空值为未测或无符合项。复查时加 --查 编号。",
    )
    if "自交" in o:
        x = o["自交"]
        result.update(
            全件相穿对=x["严格相穿对"],
            相穿区域数=x["区域数"],
            交列="编号 对数 交段总长mm 最长段中点mm",
            自交=[[r["编号"], r["相穿对数"], r["累计交段mm"], xyz(r["位置mm"])] for r in x["问题区"]],
        )
    if "首交独立复核" in o:
        result["首交复核"] = o["首交独立复核"]
    if o.get("提示"):
        result["注意"] = o["提示"]
    result.update({k: o[k] for k in ("表情", "问题图", "图记录") if k in o})
    return result


def report_chart(study, q, source, verbose, indexed=False):
    if q.get("图"):
        from chart import save

        study.update(save(study, q, source))
    for v in study["分视图"].values():
        v.pop("图", None)
    if indexed:
        data = scan_index(study)
        if "独立放样" in source:
            data["材料点"] = [[p["编号"], p.get("材料点"), p.get("层")] for p in study["问题区"]]
            data["提示"] = "独立放样按材料点复核。空值为未测或无符合项。"
        return data
    return study if verbose else brief(study)
