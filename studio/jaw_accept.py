"""Reproduce the 3.7 weld, then retest that very head with only the collar enabled."""

from copy import deepcopy
from hashlib import sha256
from time import perf_counter

import numpy as np

from morpheion_core.core import check
from storage import sha
from cpp_runner import generate, load_source
from head_accept import STUDIES, Round, exercise, read
from jaw_check import inspect
from loft_payload import publish
from storage import atomic, digest
from region_cli import evaluate
from sculpt_cli import recall
from session_client import CACHE
from shape_check import diagnose, gauges
from morpheion_core.projection import rays
from morpheion_core.surface import hinges

# The hand annotation and both geometry signatures refer only to this specimen.
# Keep the three inputs byte-for-byte from f66dfc610f76e869f93c903484c24574e2d78862.
SOURCE = STUDIES / "jaw37-head.cpp"
BASE = STUDIES / "jaw37-head-base.json"
DETAIL = STUDIES / "jaw37-head-detail.json"


def score_mark(row, p, tri, marks):
    """Only the scorer knows the annotated view. Verify a visible first hit inside the stroke."""
    point = np.array(row["峰位mm"])
    front = rays(p, tri, "X", point[None, 1:])[0]
    error = abs(front - point[0])
    mat = np.array(marks["水平与竖直投影"])
    center = np.array(marks["单片像素"]) / 2 - 0.5
    xy = center + (mat[:, :3] @ point + 1000 * mat[:, 3]) * [1, -1] / marks["每像素mm"]
    polygon = marks["圈内px"]["下颊跳变"]
    inside = False
    x, y = xy
    for (u, v), (a, b) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (v > y) != (b > y) and x < u + (y - v) * (a - u) / (b - v):
            inside = not inside
    check(inside and error < 0.002 and not row["通过"], "原接缝未命中下颊圈内可见表面")
    return dict(峰位px=xy.round(2).tolist(), 首交差mm=round(float(error), 7))


def calibrate(task, density):
    """The two faces of an open C++ plate are independent positive and negative controls."""
    source = load_source(STUDIES / "jaw.cpp")
    results = {}
    for label, params, alarm in (
        ("平面", {}, False),
        ("连续凹面", dict(底弯=0.018), False),
        ("连续凸面", dict(底弯=-0.018), False),
        ("阈下折角", dict(折角=1.8), False),
        ("阈上折角", dict(折角=2.2), True),
        ("反向错格", dict(侧=-1, 沿Z=1, 偏移=5.25, 折角=-5), True),
        ("曲率阶跃", dict(曲率差=0.05), True),
        ("另一侧移位", dict(侧=-1, 沿Z=1, 偏移=-4, 曲率差=-0.05), True),
    ):
        raw = generate(source, params, density)[0]
        mesh, summary = exercise(raw)
        p, tri = mesh["v"], mesh["f"]
        if task.live:
            observed, tri, meta = evaluate(raw, task.quiet)
            task.pids.add(meta["进程"])
            task.loads.add(meta["已开档"])
            part = meta["部件"]["量规"]
            # The formula scanner can itself warn on a deliberately creased open plate.
            check(
                not part["自交对"]
                and part["求值边界边数"] > 0
                and meta["提示"] == ["量规 " + w for w in summary["提示"]]
                and np.max(abs(p - observed)) < 5e-5,
                "曲面量规回装偏差或额外提示",
            )
            p = observed
        rows = inspect(p, tri)
        key = ("负X" if params.get("侧") == -1 else "") + "下颊跳变"
        bad = [k for k, v in rows.items() if not v["通过"]]
        check(
            bad == ([key] if alarm else []) and not any(v["缺测点向"] for v in rows.values()),
            label + " 误报、缺测或漏报",
        )
        row = rows[key]
        if alarm:
            z = params.get("沿Z")
            target = (108 if z else -38) + params.get("偏移", 0)
            check(
                row["沿"] == ("Z" if z else "Y") and abs(row["峰位mm"][2 if z else 1] - target) <= 0.5,
                label + " 方向或落点错误",
            )
        if "折角" in params and not params.get("偏移"):
            check(abs(row["峰值"][1] - abs(params["折角"])) < 0.005, label + " 标准折角读数偏差")
        if "曲率差" in params:
            check(
                row["主项"] == "曲率差每mm" and abs(row["峰值"][2] - abs(params["曲率差"])) < 0.005,
                label + " 曲率阶跃偏差",
            )
        results[label] = dict(
            输入=params, 未过=bad, 峰值=row["峰值"], 峰位mm=row["峰位mm"], 公式提示=summary["提示"]
        )
    return results


def displacement(before, after):
    """Same material indices, with both incident triangle splits checked."""
    a, p, f = before
    b, q, g = after
    check(
        np.array_equal(a["保留点"], b["保留点"])
        and np.array_equal(a["f"], b["f"])
        and np.array_equal(a["uv"], b["uv"])
        and np.array_equal(a["底面"]["v"], b["底面"]["v"]),
        "底坯、材料点、UV 或拓扑变化",
    )
    movable = np.zeros(len(p), bool)
    for ear in b["函数网格"]["耳廓"]:
        movable[ear["首点"] : ear["接区末点"] + 1 - ear["每环"]] = True
    # Portrait preset centre Z = 129.5. Protect the upper connection and the
    # whole lower silhouette in addition to the pinnae and original face.
    movable &= (p[:, 1] < -10) & (p[:, 2] > 98.5) & (p[:, 2] < 129.5)
    for lhs, rhs in ((a["v"], b["v"]), (a["original"], b["original"]), (p, q)):
        check(
            np.array_equal(lhs[:, 1:], rhs[:, 1:]) and np.array_equal(lhs[~movable], rhs[~movable]),
            "顺接越界或带动耳廓",
        )
    dx = abs(q[:, 0] - p[:, 0])
    check(0 < dx.max() < 0.2, "顺接未生效或移量过大")
    moving = dx > 1e-7
    checks = {}
    for name, faces in (("原三角划分", f), ("现三角划分", g)):
        zones = hinges(p, q, faces, np.where(moving, 0.0, 2.0), 0.5, 1)
        check(set(zones) == {"内区", "邻区"}, "接区邻边缺测")
        check(
            max(v["最大增角度"] for v in zones.values()) <= 3
            and max(v["现峰"]["前后角度"][1] for v in zones.values())
            <= max(v["原峰"]["前后角度"][0] for v in zones.values()),
            "接区或邻区新增过大折角",
        )
        checks[name] = zones
    return dict(
        点数=len(p),
        变动点=int(moving.sum()),
        最大移量mm=round(float(dx.max()), 7),
        接区外移量mm=float(dx[~movable].max()),
        同边复核=checks,
    )


def verify(live, quiet, save=False, render=False):
    from cli import main

    start = perf_counter()

    task = Round(live, quiet)
    code = load_source(SOURCE)
    base = read(BASE)
    table = gauges("头面")
    expected = [s["名称"] for s in gauges("侧颌")]
    report = dict(
        源码=sha(SOURCE),
        base_sha256=sha(BASE), detail_sha256=sha(DETAIL),
        量规=sha(STUDIES / "jaw.cpp"),
        圈注依据=sha(STUDIES / "jaw-region.json"),
        设置=gauges("侧颌"),
        口径=task.report["口径"],
        档位={},
    )

    def run(*args):
        reply, rc = main([*map(str, args), *(["--安静"] if quiet else [])])
        check(rc == 0, "侧颌复验失败 " + str(reply.get("提示", reply.get("未过"))))
        if "进程" in reply:
            task.pids.add(reply["进程"])
            task.loads.add(reply["已开档"])
            check(reply["回位"] and not reply.get("需要恢复"), "未回位")
        return reply

    def measured(raw):
        mesh, summary = exercise(raw)
        p, f, meta = task.readback(raw, mesh)
        check(not summary["提示"] and not meta.get("提示"), "头坯异常")
        return mesh, p, f, meta

    for d in (1, 2):
        entry = dict(标定=calibrate(task, d))
        report["档位"][str(d)] = entry
        blank = generate(code, base, d)[0]
        _, p, f, proof = measured(blank)
        entry.update(粗坯=inspect(p, f), 粗坯回读=proof)
        path = publish(blank)
        # Explicitly restore the historical head preset with the frozen strokes,
        # leaving the current ear weld and all tests under examination.
        head = ("雕刻", path, DETAIL, "--立耳", "--耳高", -3.5)
        old_key = run(*head, "--耳前顺接", 0)["雕刻码"]
        original = recall(old_key)[0]
        # Isolate the welding step from both the original C++ and every facial stroke.
        skin = deepcopy(original)
        del skin["部件"][0]["形体"]["立耳"]
        _, p, f, proof = measured(skin)
        entry.update(接耳前=inspect(p, f), 接耳前回读=proof)
        for test in ("粗坯", "接耳前"):
            check(all(t["通过"] for t in entry[test].values()), test + " 应为阴性对照")
        key = run(*head)["雕刻码"]
        revised = recall(key)[0]
        reverted = run("雕刻", key, "--耳前顺接", 0)["雕刻码"]
        recalled, parent = recall(reverted)
        check(
            recalled == original and parent == key and run("雕刻", reverted, "--撤")["雕刻码"] == key,
            "顺接切换或撤回未复原",
        )
        old, new = measured(original), measured(revised)
        entry["位移"] = displacement(old[:3], new[:3])
        for label, (mesh, p, f, proof), k, model in (
            ("原接缝", old, old_key, original),
            ("顺接", new, key, revised),
        ):
            previous = None if label == "原接缝" else entry["原接缝"]["半毫米"]
            all_rows = diagnose(p, f, table, model["部件"][0]["形体"], previous)
            fine = inspect(p, f, step=0.25)
            for rows in (all_rows, fine):
                bad = [name for name, row in rows.items() if not row["通过"]]
                check(bad == (expected if previous is None else []), label + " 报警不符 " + str(bad))
                check(not any(rows[name]["缺测点向"] for name in expected), label + " 缺测")
            entry[label] = dict(
                雕刻码=k,
                回读=proof,
                半毫米={name: all_rows[name] for name in expected},
                四分之一毫米=fine,
            )
            if previous is None:
                signature = sha256(
                    mesh["v"].astype("<f8").tobytes() + mesh["f"].astype("<u4").tobytes()
                ).hexdigest()
                # The annotation is loaded after detection, never passed to the tool.
                marks = read(STUDIES / "jaw-region.json")
                check(signature == marks["成形点面SHA256"][str(d)], "原样件点面与圈注基线不符")
                entry.update(
                    原稿点面SHA256=signature,
                    圈内=score_mark(all_rows[expected[0]], p, f, marks),
                    加密圈内=score_mark(fine[expected[0]], p, f, marks),
                )
        for name in expected:
            before = entry["原接缝"]["半毫米"][name]
            after = entry["顺接"]["半毫米"][name]
            at = next(t["原峰同位"] for t in after["分线"] if t["沿"] == before["沿"])
            check(
                before["主项"] == "切向差度" and at and at[1] < 0.5 * before["峰值"][1],
                name + " 同位切向差未下降",
            )
        if d == 2:
            for grade in ("半毫米", "四分之一毫米"):
                for row in entry["顺接"][grade].values():
                    check(
                        not any(line["单线"]["超线点"] for line in row["分线"]), "细坯单线仍有超限跳变"
                    )
        region = run(
            "区域", old_key, "--保护区", STUDIES / "portrait-guard.json", *(["--回装"] if live else [])
        )
        check(region["侧颌"]["未过"] == expected, "区域入口漏报接区")
        entry["原稿区域"] = region

    result = dict(
        原码=old_key,
        雕刻码=key,
        下颊原峰px=entry["圈内"]["峰位px"],
        两档标定=sum(len(t["标定"]) for t in report["档位"].values()),
        双侧切向差度=[
            [entry[v]["半毫米"][name]["峰值"][1] for name in expected] for v in ("原接缝", "顺接")
        ],
        接区外移量mm=entry["位移"]["接区外移量mm"],
        最大移量mm=entry["位移"]["最大移量mm"],
    )
    if save:
        out = run("放样", key, "--样件")
        proof = out["回读"]["头坯"]
        check(proof["求值点"] == len(new[1]) and proof["含修前键"], "样件回读不符")
        result["样件"] = out["样件"]
        report["样件回读"] = proof
    if render:
        for name in ("灰模", "斑马"):
            window = (55, -25, 116, 92) if name == "灰模" else (55, -35, 108, 54)
            result[name] = run(
                "放样",
                key,
                "--出图",
                "--" + name,
                "--定窗",
                *window,
                "--视角",
                "[[-90,0]]",
                "--对照",
                old_key,
            )["图片"]
        result["四角度"] = run(
            "放样", key, "--出图", "--灰模", "--视角", "[[0,0],[-21,4,15],[-90,0],[-173,12]]"
        )["图片"]
    if live:
        check(
            task.loads == {0} and len(task.pids) == 1,
            "空场景或进程变化",
        )
        report.update(方式="空场景", 进程=next(iter(task.pids)), 已开档=next(iter(task.loads)))
    report.update(输出=result, 用时秒=round(perf_counter() - start, 3))
    path = CACHE / "head-check" / (digest(report)[:16] + ".json")
    check(not path.parent.is_symlink(), "复验目录不能为链接")
    path.parent.mkdir(exist_ok=True, parents=True)
    atomic(path, report)
    return dict(**result, 证据=str(path))
