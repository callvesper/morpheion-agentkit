"""End-to-end checks on independent practice objects, using the public station commands."""

from morpheion_core import json_io as json
from pathlib import Path

import numpy as np

from morpheion_core.core import check
from loft_cli import exposure
from morpheion_core.routes import canonical

D = Path(__file__).resolve().parent / "samples"


def verify(render, export, quiet):
    from cli import main

    sleeve, pin, arm, initial, bent = (
        str(D / (name + ".json")) for name in ("sleeve", "pin", "forearm", "sleeve-base", "sleeve-arc")
    )
    workers = set()
    loads = set()
    start = 0

    def run(*args, code=0):
        nonlocal start
        reply, rc = main([*args, *(["--安静"] if quiet else [])])
        check(rc == code, "复验结果异常 " + str(reply.get("提示", args[0])))
        if "进程" in reply:
            workers.add(reply["进程"])
            loads.add(reply["已开档"])
            start += reply["启动次数"]
            check(reply.get("回位") and not reply.get("需要恢复"), "后台没有完整回位")
        return reply

    fit = run("放样", sleeve, "--合件", arm, "--回装")
    pair = fit["部件间"][0]
    check(
        not pair["交叉对"]
        and pair["双向顶点采样最小距离mm"] > 1
        and pair["邻点"]["暮铃袖"]["层"] == "内面",
        "袖胎间距或最近点定位异常",
    )
    for name, data in fit["部件"].items():
        check(not (data["自交对"] or data["求值边界边数"]), name + " 求值封闭性异常")
    result = dict(配合=pair, 装饰贴合=fit["装饰贴合"])
    design, rc = main(["轮廓", "--拟合", str(D / "shell.json")])
    check(not rc, "图纸标定失败")
    for closed in (False, True):
        sample, rc = main(["轮廓", canonical(dict(design, 封口=closed)), "--目标", canonical(design),
                           "--限差", "0.0001", "--回装", "--安静"])
        check(not rc and sample["进程"] in workers and not sample["已开档"], "放样外缘实测失败")
    result["外形复测"] = sample["外形"]
    # A thin shell cuts into the beads under the original placement rule.
    bad = json.loads(Path(sleeve).read_text())
    part = bad["部件"][0]
    for bead in part["珠饰"]:
        bead.pop("镶圈", None)
        bead["抬高"] = bead["半径"] * 0.52
    before = run("放样", canonical(bad), "--回装", code=2)
    check(before["装饰贴合"]["穿内面对"] > 0 and not fit["装饰贴合"]["需复核"], "装饰穿内漏报")
    result["原珠位穿内面对"] = before["装饰贴合"]["穿内面对"]

    # A floating pearl, followed by crossed bodies. Neither may be certified clear.
    shape = dict(截面=[[0, 18, 23], [20, 20, 23]])
    a = dict(名称="甲", 形体=shape, 珠饰=[dict(轨迹=[[0.5, 0]], 抬高=3)])
    b = dict(名称="乙", 形体=dict(截面=[[0, 18, 23, 3, 0], [20, 20, 23, 4, 0]]))
    crossing = run("放样", canonical(dict(部件=[a, b])), "--回装", code=2)
    check(
        crossing["装饰贴合"]["悬空采样"] == 1
        and crossing["部件间"][0]["交叉对"] > 0
        and len(crossing["部件间"][0]["首对邻点"]) == 2,
        "悬空或主体交叉漏报",
    )
    result["反例"] = dict(悬空采样=1, 主体交叉对=crossing["部件间"][0]["交叉对"])
    if export:
        items = {}
        for label, file in (("暮铃袖", sleeve), ("栖羽簪", pin)):
            item = run("放样", file, "--样件")
            check(item["回读"] and Path(item["样件"]).is_file(), "缺样件回读")
            items[label] = {k: item[k] for k in ("样件", "记录", "回读")}
        check(
            items["暮铃袖"]["回读"]["暮铃袖"]["修前求值摘要"]
            != items["暮铃袖"]["回读"]["暮铃袖"]["求值摘要"],
            "未覆盖修前与修后两态",
        )
        result["独立样件"] = items
    else:
        run("放样", pin, "--回装")
    if render:
        images = {}

        def shot(label, file, *options):
            row = run("放样", file, "--出图", *options)
            record = exposure(row["图片"])
            check(
                record["pixel_provenance"] == "FITTED"
                and len(record["逐次设备"]) == (1 if record["原稿"] is None else 2),
                "缺放样来源或设备记录",
            )
            for frame in record["逐次设备"]:
                check(
                    {k for k, n in frame["设备"]} == {"CUDA", "CPU"}
                    and any(k == "CUDA" and "RTX 3060" in n for k, n in frame["设备"]),
                    "混合渲染设备不符",
                )
            images[label] = row["图片"]
            return row["图片"]

        image = shot("暮铃袖", sleeve)
        automatic = json.loads(Path(sleeve).read_text())
        automatic["部件"][0]["布纹"] = "自动"
        fabric = shot("缎面反光", sleeve, "--原材", "--对照", canonical(automatic))
        lights = exposure(fabric)["机位"]
        check(
            lights["着色"] == "配方材质" and lights["几何"][0] == lights["几何"][1],
            "缎面对照混入了几何变化",
        )
        x, y = 1078, 434
        ref = run("图点", fabric, str(x), str(y), str(x), str(y + lights["单片像素"][1]))["图点"]
        check(
            ref[0]["命中mm"] == ref[1]["命中mm"] and ref[0]["定位"] == ref[1]["定位"],
            "缎面对照未击中同一处",
        )
        result["缎面对照"] = dict(点=ref[0]["定位"], 几何相同=True)
        shot("栖羽簪", pin, "--视角", "[[8,9],[75,-10],[-145,18]]", "--曝光", "-0.6")
        shot("起稿到精修", sleeve, "--裸形", "--对照", initial)
        aligned = run("放样", bent, "--对齐", "--配方")
        striped = shot(
            "腕部反射",
            sleeve,
            "--裸形",
            "--斑马",
            "--局部",
            "4.4",
            "225",
            "47",
            "--对照",
            canonical(aligned),
        )
        both = run("图点", striped, "480", "480", "1440", "480")["图点"]
        check(
            [i["版本"] for i in both] == ["原稿", "试形"] and all(i["命中"] == "主体" for i in both),
            "对照图行列定位异常",
        )
        command = ["图点", image, "1103", "409"]
        hits = run(*command, "0", "0", "1086", "585", "1291", "912", "--明细")["图点"]
        check(
            [i["命中"] for i in hits] == ["主体", "背景", "珠饰", "主体"]
            and hits[0]["层"] == "外面"
            and hits[3]["层"] == "内面",
            "图点未正确区分遮挡或内外",
        )
        recipe = run(*command, "--平移", "2", "-1", "26", "--配方")
        log = run("放样", canonical(recipe))["部件"]["暮铃袖"]["修形"]
        check(not any(t["后笔带动mm"] for t in log), "图移影响了前笔目标")
        moved = shot("像素试移", canonical(recipe))
        now = run("图点", moved, "1105", "408", "--明细")["图点"][0]
        first = hits[0]
        cameras = [exposure(im)["机位"] for im in (image, moved)]
        check(
            all(cameras[0][k] == cameras[1][k] for k in ("每像素mm", "试样到机位", "单片像素"))
            and first["同移定位"] == now["同移定位"],
            "机位或重取三角面发生变化",
        )
        axes = np.array(first["每像素位移mm"])
        err = np.array(first["命中mm"]) + np.array([2, -1]) @ axes - now["命中mm"]
        gap = float(np.linalg.norm(err))
        reprojection = float(np.linalg.norm(err @ axes.T / cameras[0]["每像素mm"] ** 2))
        check(gap < 0.002 and reprojection < 0.01, "图点重取误差过大")
        result.update(
            样片=images,
            图移复验=dict(
                由=first["像素"],
                至=now["像素"],
                空间偏差mm=round(gap, 7),
                图面偏差px=round(reprojection, 6),
                前笔最大带动mm=max(t["后笔带动mm"] for t in log),
            ),
        )
    check(len(workers) == len(loads) == 1 and start <= 1, "重复开档或切换了后台")
    return dict(**result, 进程=workers.pop(), 累计开档=loads.pop(), 启动次数=start, 回位=True)
