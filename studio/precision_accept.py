"""Analytic non-character specimens. Local length units are millimetres."""

import numpy as np
from morpheion_agentkit.cage import Cage


def sample(kind="凹沟", n=81, angle=0.0, offset=0.0, amount=0.28, skew=0.0):
    x, y = np.meshgrid(np.linspace(-20, 20, n), np.linspace(-20, 20, n))
    x = x + skew * y
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    u, v = c * x + s * y - offset, -s * x + c * y
    taper = np.exp(-0.5 * (v / 6) ** 2)
    z = 0.006 * x * x - 0.004 * y * y + 0.002 * x * y
    if kind in ("凹沟", "凸脊"):
        z += amount * (-1 if kind == "凹沟" else 1) * np.exp(-0.5 * (u / 0.85) ** 2) * taper
    elif kind == "台阶":
        z += 0.5 * amount * np.tanh(u / 0.45) * taper
    elif kind == "短折":
        z += 0.5 * amount * abs(u) * np.exp(-0.5 * (v / 4) ** 2)
    elif kind == "波纹":
        z += 0.35 * amount * np.cos(2 * np.pi * u / 2.7) * taper
    elif kind == "圆柱":
        z = np.sqrt(28**2 - x * x)
    elif kind != "平顺":
        raise ValueError("未知试片")
    cage = Cage("试片")
    cage.add(np.stack((x, y, z), axis=-1).reshape(-1, 3))
    for i in range(n - 1):
        for j in range(n - 1):
            k = i * n + j
            cage.face([k, k + 1, k + n + 1, k + n])
    return dict(部件=[cage.recipe(False)[0]])


def matrix():
    """Fixed population of five signals at three densities, four parameterisations."""
    from morpheion_agentkit.landform import inspect
    from morpheion_agentkit.loft import build
    from morpheion_agentkit.core import check

    count = agree = missing = 0
    errors = []
    for kind in ("凹沟", "凸脊", "台阶", "短折", "波纹"):
        for n in (61, 81, 101):
            for angle, skew in ((0, 0), (42, 0.2), (77, 0.45), (132, -0.25)):
                doc = sample(kind, n, angle, skew=skew)
                mesh = build(doc["部件"][0]["形体"])[0]
                r = inspect(mesh, n * n // 2, 8, cap=39)
                count += 1
                agree += sum(s["现状"].get("峰型") == kind for s in r["尺度"])
                missing += r["缺测"]
                if r["主特征"] != kind:
                    errors.append([kind, n, angle, skew, r["主特征"]])
    check(not errors and not missing, f"矩阵有 {missing} 个缺测，类别不符 {errors}")
    return dict(组数=count, 主特征吻合=count - len(errors), 单档吻合=agree, 单档数=count * 3, 缺测=missing)


def verify(quiet=True, wide=False):
    from morpheion_agentkit.core import check
    from morpheion_agentkit.packet import unpack
    from morpheion_agentkit.routes import canonical
    from morpheion_agentkit.micro import MODES
    from region_cli import evaluate
    from pose_accept import paired_args
    from precision_cli import diagnose
    from series_cli import run, example, command
    import json

    base = sample()
    shifted = sample(offset=4)
    failure, rc = diagnose(shifted, 3280, 8, previous=base, live=True, verbose=True, quiet=quiet)
    check(rc == 2 and failure["疑似转移"] and not failure["缺测"], "未发现转移")
    pid = failure["进程"]
    p, f, meta = evaluate(shifted, quiet)
    check(pid == meta["进程"] and not meta["已开档"] and meta["回位"], "回装进程变化")
    for i in range(len(failure["选区"])):
        unpack(failure, i + 1, p, f)
    check(any(t["名称"].startswith("疑似转移") for t in failure["选区"]), "缺转移定位")
    check(all(s["同点"]["疑似转移"] for s in failure["尺度"]), "未在三个尺度发现转移")

    def check_worker(out):
        check(out["进程"] == pid and not out["已开档"], "复验后台变化")

    kinds = {}
    for label in ("凹沟", "凸脊", "台阶", "波纹", "短折", "平顺", "圆柱"):
        doc = sample(label, 61, angle=42, skew=0.2)
        r, rc = diagnose(doc, 1860, 8, cap=39, live=True, quiet=quiet)
        check_worker(r)
        check(not rc and r["主特征"] == ("平顺" if label == "圆柱" else label), "试片类别异常 " + label)
        kinds[label] = r["主特征"]
    errors = []

    def live(d, ops):
        result, rc = run(d, ops, live=True, verbose=True, quiet=quiet)
        check_worker(result)
        check(not rc and not result["静区峰移mm"] and result["重放一致"], "精修回装失败")
        errors.append(result["回装峰差mm"])
        return result

    pole = live(disk(), [dict(精修="抚平", 定位=0, 半径=4.0, 强度=0.5)])
    check(abs(pole["累计峰移mm"] - 0.015) < 1.0e-6 and not pole["复查"][0]["提示"], "高阶邻接点回装差异")
    blend = {}
    for kind in ("凹沟", "凸脊", "台阶", "短折", "波纹"):
        out = live(sample(kind, angle=23), [dict(精修="顺接", 定位=3280, 半径=8)])
        r = out["逐笔"][0]
        a, b = (r[k]["内区均方根mm"] for k in ("顺接前", "顺接后"))
        check(b < a * 0.7 and r["复查"]["邻区"] and not r["复查"]["疑似转移"], "顺接未改善 " + kind)
        blend[kind] = [a, b]
    for mode in MODES:
        params = dict(精修=mode, 定位=3280, 半径=8)
        if mode == "体量补偿":
            params["补量mm3"] = 2.0
        else:
            params["强度"] = 0.65
        kind = {"抚平": "波纹", "削峰": "凸脊", "锐化": "凸脊", "松弛": "短折"}.get(mode, "凹沟")
        for preserve in [False, True] if mode in ("填沟", "抚平", "顺接") else [False]:
            result = live(sample(kind, angle=23), [dict(params, 保持体量=preserve)])
            r = result["逐笔"][0]
            check(not r["超限"] and r["峰移mm"] > 0 and not r["复查"]["保护偏差mm"], "精修方向或保护有误")
            if preserve or mode == "体量补偿":
                target = params.get("补量mm3", 0.0)
                check(abs(r["净扫量mm3"] - target) < 1e-7 and r["绝对扫量mm3"] > 0.001, "扫量偏差")
    doc, _ = example()
    ops = [dict(半径=10, 控点=[dict(定位=k, 位移=[0, 0, 0.17])]) for k in (840, 847)]
    solved = live(doc, ops + ["联解"])
    joint = solved["联解"][0]
    check(
        joint["原目标误差mm"] > 0.02
        and not joint["最大目标误差mm"]
        and joint["折角差度"] < joint["联解前折角差度"],
        "联解未恢复约束",
    )
    orig = solved["复查"][0]
    again = live(doc, solved["重放笔"])
    check(again["配方"] == solved["配方"] and orig == again["复查"][0], "联解重放差异")
    for fail in (False, True):
        args = paired_args(0.35 if fail else 2.0)
        first = json.loads(args[3])
        second = (
            dict(first, 控点=[dict(定位=220, 位移=[0, 0, -0.15])])
            if fail
            else dict(半径=5, 控点=[dict(定位=214, 法向=0.03)], 保持前笔=True)
        )
        compared, rc = command(
            [args[0], canonical([first, second]), "--控制", args[1], "--扫段", "4", *args[4:]], True, quiet
        )
        check_worker(compared)
        sequence = [row["动作"] for row in compared["逐步回装"]]
        check(
            len(sequence) == 2
            and all(r["复测档数"] == 9 and r["重叠档数"] == 8 and not r["未覆盖"] for r in sequence),
            "逐步动作未全覆盖",
        )
        if fail:
            check(
                rc == 2
                and "配方" not in compared
                and sequence[0]["扫段"]["穿插档"]
                and not sequence[1]["未过"],
                "第一笔动作穿插被末笔遮蔽",
            )
        else:
            check(
                not rc
                and not compared["未过"]
                and not compared["未覆盖"]
                and all(not any(r[k] for k in ("笔外峰移mm", "保护峰移mm", "静区峰移mm")) for r in sequence),
                "逐笔复验未过",
            )
    result = dict(
        进程=pid,
        已开档=0,
        类别=kinds,
        十六邻面峰移mm=pole["累计峰移mm"],
        转移选区数=len(failure["选区"]),
        顺接均方根mm=blend,
        精修方式数=len(MODES),
        联解=joint,
        静区峰移mm=0,
        回装峰差mm=max(errors),
        逐步动作档数=[9, 9],
        拦截首笔穿插=True,
    )
    if wide:
        result["交叉验证"] = matrix()
        result["外扩复查"] = extended_checks()
        result["偏心扰动"] = off_center()
    return result


def disk():
    """A closed fan of sixteen triangles around one material vertex."""
    cage = Cage("环片")
    a = np.arange(16) * np.pi / 8
    cage.add([[0.0, 0.0, 0.03]])
    for i in range(1, 11):
        cage.add(np.column_stack((i * np.cos(a), i * np.sin(a), np.zeros_like(a))))
        for j in range(16):
            x = (i - 1) * 16 + j + 1
            y = (i - 1) * 16 + (j + 1) % 16 + 1
            cage.face([0, x, y] if i == 1 else [x - 16, x, y, y - 16])
    return dict(部件=[cage.recipe(False)[0]])


def extended_checks():
    """Sample two millimetres beyond the stroke, on identical material stations."""
    from morpheion_agentkit.core import check
    from morpheion_agentkit.landform import inspect
    from morpheion_agentkit.loft import build
    from morpheion_agentkit.series import Stack

    data = {}
    for label in ("凹沟", "凸脊", "台阶", "短折", "波纹"):
        m = build(sample(label, angle=23)["部件"][0]["形体"])[0]
        s = Stack(m).apply([dict(精修="顺接", 定位=3280, 半径=8)])
        report = inspect(m, 3280, 10, scales=[2.8, 4.4, 6.4], other=s.mesh["v"], cap=79)
        check(
            not report["缺测"]
            and not report["疑似转移"]
            and all(not e["同点"]["新增超限点"] for e in report["尺度"]),
            label + "外圈需复核",
        )
        data[label] = [[e["原面"]["峰值mm"], e["现状"]["峰值mm"]] for e in report["尺度"]]
    return data


def perturbations():
    """A second, reproducible set of offsets, densities and small height noise."""
    from morpheion_agentkit.loft import build

    rng = np.random.default_rng(4826)
    for kind in ("凹沟", "凸脊", "台阶", "短折", "波纹"):
        for n in (65, 73, 89, 97):
            angle, skew, shift, amplitude = (
                float(rng.uniform(a, b)) for a, b in ((6, 173), (-0.32, 0.32), (-0.9, 0.9), (0.14, 0.32))
            )
            scene = sample(kind, n, angle, shift, amplitude, skew)
            mesh = build(scene["部件"][0]["形体"])[0]
            mesh["v"][:, 2] += rng.uniform(-0.001, 0.001, n * n)
            yield kind, n * n // 2, mesh


def off_center():
    from morpheion_agentkit.landform import inspect
    from morpheion_agentkit.core import check
    from morpheion_agentkit.series import Stack

    matched = changes = transfers = 0
    dense = []
    for kind, k, m in perturbations():
        s = Stack(m)
        r = s.stroke(dict(精修="顺接", 定位=k, 半径=8))["row"]
        check(r["顺接后"]["内区均方根mm"] < r["顺接前"]["内区均方根mm"], "偏心内区未改善")
        report = inspect(m, k, 8, other=s.mesh["v"], cap=43)
        if sum(item["原面"].get("峰型") == kind for item in report["尺度"]) >= 2:
            matched += 1
        transfers += int(report["疑似转移"])
        changes += report["新增超限项"]
        check(not report["缺测"], "偏心试验缺测")
        if kind == "短折":
            check("短折顺接" in r, "未启用折线局部顺接")
            fine = inspect(m, k, 8, other=s.mesh["v"], cap=181)
            check(not fine["缺测"] and not fine["疑似转移"], "加密后仍疑似挪折")
            dense.append(fine["新增超限项"])
    check(matched == 20 and not transfers, "偏心试验类别或转移异常")
    return dict(
        组数=20, 原面多数吻合=matched, 疑似转移组=transfers, 新增超限项=changes, 短折加密新增超限项=dense
    )
