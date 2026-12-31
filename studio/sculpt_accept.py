"""Compare the C++ control and the projected-sculpt route on the same material lattice."""

from time import perf_counter

import numpy as np

from morpheion_agentkit.core import check
from storage import sha
from cpp_runner import generate
from head_accept import SOURCE, STUDIES, Round, exercise, read
from loft_payload import publish
from storage import atomic, digest
from portrait_gauge import inspect as inspect_profile
from region_scan import scan
from region_cli import chart, exclude_roots
from sculpt_cli import current, recall
from session_client import CACHE
from shape_check import diagnose, gauges
from structure_accept import ear_trial, exercise_controls, eye_line, recovery_trials
from morpheion_agentkit.routes import canonical


def effort(key, run):
    """Capture exact CLI text. A tokenizer can count it later without becoming a runtime dependency."""

    def capture(*args):
        argv = ["雕刻", key, *args]
        reply = run(*argv)
        return reply, ["./cli " + " ".join(argv), canonical(reply) + "\n"]

    readout, q = capture("--查", "鼻尖", "--查", "鼻翼", "--查", "鼻梁")
    levels = readout["深度mm"]
    levels["鼻尖"][0] = round(levels["鼻尖"][0] + 0.4, 7)
    manual, a = capture(
        *(word for label in sorted(levels) for word in ("--定", label, canonical(levels[label])))
    )
    relative, b = capture("--推", "鼻尖", ".4", "--护", "鼻翼", "--护", "鼻梁")
    area, c = capture("--推", "鼻尖", ".4", "--护片", "鼻翼", "3", "--护片", "鼻梁", "3")
    check(manual["雕刻码"] == relative["雕刻码"], "手填深度和命名推量没有得到同一结果")
    manual_eye, moving = capture(
        *(s for name in ("眼窝", "眉弓", "眼球面", "上睑", "下睑") for s in ("--移", name, "1", "0"))
    )
    grouped_eye, eye = capture("--眼距", "2")
    check(manual_eye["雕刻码"] == grouped_eye["雕刻码"], "眼距联动和五笔平移没有得到同一结果")
    cases = {"手填": [q, a], "按名": [b], "按片": [c], "逐层": [moving], "眼距": [eye]}
    return dict(
        同件=relative["雕刻码"],
        护片=area["雕刻码"],
        计数样本=cases,
        返回字节={
            k: sum(len(response.encode()) for _, response in commands) for k, commands in cases.items()
        },
    )


def verify(live, quiet, save=False, render=False):
    from cli import main

    start = perf_counter()

    task = Round(live, quiet)
    table = gauges("头面")
    role = read(STUDIES / "portrait.json")
    base = read(STUDIES / "head-base.json")
    reference = read(STUDIES / "portrait-reference.json")
    zones = read(STUDIES / "portrait-guard.json")
    check(len(table) == 31 and base["粗模"] == 1, "头面验收需要完整截线和无浮雕的粗模")
    report = dict(
        源码=sha(SOURCE),
        雕刻层=sha(STUDIES / "head-detail.json"),
        设置=table,
        口径=task.report["口径"],
        档位={},
    )

    def run(*args):
        result, rc = main([*map(str, args), *(["--安静"] if quiet else [])])
        check(
            not rc, "雕刻复验未通过 " + str(args[0]) + " " + str(result.get("未过", result.get("提示")))
        )
        if "进程" in result:
            task.pids.add(result["进程"])
            task.loads.add(result["已开档"])
            check(result["回位"] and not result.get("需要恢复"), "雕刻未回位")
        return result

    def measured(raw, *, expected_fixture_warnings=()):
        mesh, summary = exercise(raw)
        p, tri, proof = task.readback(raw, mesh)
        warnings = proof.get("提示", [])
        expected = list(expected_fixture_warnings) if live else []
        check(
            not summary["提示"] and warnings == expected,
            "试样提示与预期不符 " + str(warnings + summary["提示"]),
        )
        return mesh, p, tri, proof

    def inspect(raw, legacy=False):
        mesh, p, tri, proof = measured(raw)
        skin = chart(mesh, p)
        index = scan(skin["v"], skin["函数网格"], exclude_roots(mesh, zones))
        check(not index["区数"], "未保护区发现新候选")
        checks = table if not legacy else [s for s in table if not s.get("耳区") and "线" in s]
        lines = diagnose(p, tri, checks, raw["部件"][0]["形体"])
        bad = [k for k, v in lines.items() if not v["通过"]]
        check(not bad, "雕刻形检未过 " + "、".join(bad))
        profile = inspect_profile(p, tri, reference, mesh["函数网格"].get("耳廓", ()), verbose=True)
        return dict(回装=proof, 截线=lines, 筛查=index, 轮廓=profile), mesh, p, tri

    def edit(*args):
        result = run("雕刻", *args, "--形检", "头面", *(["--回装", "--明细"] if live else []))
        check(
            result["形检"] == len(table) and not result.get("自交") and not result.get("开口边"),
            "雕刻拓扑或截线不符",
        )
        if "目标最大差mm" in result:
            check(result["目标最大差mm"] <= 0.001, "目标深度未达标")
        if "护片点" in result:
            check(result["护片点"] > 0 and result["护片最大差mm"] <= 0.00005, "护片不符")
        return result

    low = None
    densities = []
    for d in (1, 2):
        raw, meta, _ = generate(task.code, base, d)
        raw_path = publish(raw)
        m, p, tri, proof = measured(raw)
        blank = diagnose(p, tri, table)
        missing = [k for k, t in blank.items() if not t["通过"]]
        check({"鼻尖", "鼻梁", "上睑沟", "下睑沟", "唇缝", "下唇"} <= set(missing), "粗模反例失效")
        t = perf_counter()
        applied = run("雕刻", raw_path, "头面", "--形检", "头面")
        key = applied["雕刻码"]
        elapsed = round(perf_counter() - t, 4)
        recipe = recall(key)[0]
        post, after, observed, faces = inspect(recipe)
        profile = post["轮廓"]
        check(not profile["未过"], "脸缘缺测或正面颏底反折")
        check(
            max(profile[k]["绝对差中位与峰px"][1] for k in ("画面左缘px", "画面右缘px")) <= 11
            and np.max(np.abs(profile["颏底最低点差px"])) < 6
            and np.max(np.abs(profile["画面右耳垂最低点差px"])) < 6,
            "固定机位下的脸缘、耳垂或颏底偏离",
        )
        widths = profile["正面颏底"]["宽mm"]
        check(
            48 <= widths["70"] <= 53 and widths["80"] >= 72 and widths["90"] >= 91, "颏底或下颌宽度偏离"
        )
        kept = after["保留点"]
        densities.append(len(observed))
        check(
            np.array_equal(after["底面"]["original"], m["v"])
            and np.array_equal(after["底面"]["f"], m["f"])
            and np.array_equal(after["original"][: len(kept)], m["v"][kept])
            and len(after["函数网格"]["耳廓"]) == 2,
            "原粗模、耳根外材料映射或耳廓数量不符",
        )
        old_pen = read(STUDIES / "head-detail.json")
        old_pen["雕刻"] += read(STUDIES / "ear-reject.json")
        legacy = run("雕刻", raw_path, canonical(old_pen), "--配方")
        _, old_points, old_faces, old_proof = measured(legacy)
        negative = diagnose(old_points, old_faces, gauges("耳廓"))
        failed = [k for k, v in negative.items() if not v["通过"]]
        check({"耳背间隙", "耳廓厚度", "负X耳背间隙", "负X耳廓厚度"} <= set(failed), "贴面耳被误收")
        gap = min(min(post["截线"][k]["读数mm"]) for k in ("耳背间隙", "负X耳背间隙"))
        check(recall(run("雕刻", key, "--撤")["雕刻码"])[0] == raw, "初次撤回未返回粗模")
        entry = dict(
            函数粗模秒=meta["求值秒"],
            雕刻含形检秒=elapsed,
            粗模回装=proof,
            贴面耳反例=dict(未过=failed, 回装=old_proof),
            耳背抽检最小间隙mm=gap,
            耳根外原材料点=len(kept),
            反例缺项=missing,
            粗模=str(raw_path),
            雕刻码=key,
            雕刻=post,
        )
        report["档位"][str(d)] = entry
        patch = edit(
            key, "--推", "鼻尖", ".4", "--护片", "鼻翼", "3", "--护片", "鼻梁", "3", "--同窗", "5", "14"
        )
        # This is an intentional 0.4 mm change, with its own regression limits.
        # Clean-surface reconstruction uses the independent head_score limits.
        angles = (
            {k: v["最大增角度"] for k, v in patch["同窗"]["修前三角划分"].items()}
            if live
            else patch["同窗最大增角度"]
        )
        limits = {"内区": (3.0, 2.5)[d - 1], "邻区": (2.8, 2.0)[d - 1]}
        check(all(angles[k] <= limit for k, limit in limits.items()), "鼻尖或护片过渡增角异常")
        entry.update(同窗增角度=angles, 同窗上限度=limits)
        check(abs(patch["实推mm"]["鼻尖"][0] - 0.4) < 0.001, "鼻尖推量偏差过大")
        check(run("雕刻", patch["雕刻码"], "--撤")["雕刻码"] == key, "撤笔未恢复同一记录")
        entry["推鼻尖护两片"] = patch
        entry["耳轮成形笔"] = ear_trial(recipe, after, observed, faces, measured)
        entry["成形盲修"] = recovery_trials(recipe, after, observed, d, zones, task.limits, measured)
        entry["联动与换坯"] = exercise_controls(
            d, task, base, key, patch["雕刻码"], edit, run, measured, observed
        )
        if d == 1:
            low = patch["雕刻码"]
            continue
        entry["上睑采样"] = eye_line(observed, faces, current(recipe))
        cost = effort(key, run)
        check(cost["护片"] == patch["雕刻码"], "离线与回装配方不一致")
        report["交互成本"] = cost
        full, meta, _ = generate(task.code, role, d)
        analytic, _, full_points, full_tri = inspect(full, True)
        report["全函数对照"] = dict(生成秒=meta["求值秒"], 配方=str(publish(full)), **analytic)
        # The full analytic control retains the historical UV distribution.
        # Compare identical front-view rays, never corresponding row numbers.
        from morpheion_agentkit.projection import rays

        probes = np.array(
            [[x, z] for x in range(-44, 45, 4) for z in range(108, 173, 4)]
            + [[x, z] for x in range(-24, 25, 4) for z in range(84, 108, 4)]
        )
        diff = rays(observed, faces, "-Y", probes) - rays(full_points, full_tri, "-Y", probes)
        check(np.isfinite(diff).all(), "两路线同窗缺测")
        report["面前首交两路线差P50P95峰mm"] = np.percentile(abs(diff), [50, 95, 100]).round(6).tolist()
        nose = edit(key, "--推", "鼻尖", ".4", "--护", "鼻翼", "--护", "鼻梁")
        ears = edit(key, "--推", "耳轮", ".25", "--护", "耳垂", "--护", "对耳轮")
        lips = edit(key, "--推", "唇缝", "-.15", "--护", "上唇", "--护", "下唇", "--护片", "鼻翼", "3")
        for row, name, delta in ((nose, "鼻尖", 0.4), (ears, "耳轮", 0.25), (lips, "唇缝", -0.15)):
            for label, values in row["实推mm"].items():
                check(
                    np.max(abs(np.array(values) - (delta if label == name else 0))) < 0.001,
                    "实际位移超差 " + label,
                )
            entry[name] = row

        # Point constraints alone do not constrain the adjacent disk. Measure both on the same points.
        def face_drift(op):
            changed = recall(op["雕刻码"])[0]
            _, trial, _, _ = measured(changed)
            region = (np.linalg.norm(observed[:, [0, 2]] - [8.5, 113.5], axis=1) <= 3) & (
                observed[:, 1] < -55
            )
            return round(float(np.linalg.norm(observed[region] - trial[region], axis=1).max()), 7)

        motion = [face_drift(r) for r in (nose, patch)]
        check(motion[0] > 0.01 and motion[1] < 0.00005, "点与片保护反例未成立")
        report["鼻翼三毫米内点护片护峰mm"] = motion

    replay = run("函数", SOURCE, "--沿用", low, "--倍率", "2", "--配方")
    high = edit(publish(replay), "--查", "鼻尖")
    target = current(recall(low)[0])["目标深度"]["鼻尖"][0]
    error = round(abs(high["深度mm"]["鼻尖"][0] - target), 7)
    check(error < 0.001, "加密重放漂移")
    report["加密重放"] = dict(粗模指定深度mm=target, 加密绝对差mm=error, 结果=high)
    result = dict(
        雕刻码=key,
        形检组数=len(table),
        成形盲修=sum(len(item["成形盲修"]) for item in report["档位"].values()),
        耳背抽检最小间隙mm=gap,
        贴面耳拒收=True,
        换坯投影峰mm=max(
            v["联动与换坯"][case]["换坯"]["随形偏差mm"]
            for v in report["档位"].values()
            for case in ("同档宽脸", "跨档偏侧")
        ),
        密度=densities,
        加密绝对差mm=error,
        鼻翼点护片护峰mm=motion,
        撤回=True,
        返回字节=cost["返回字节"],
    )
    if save:
        out = run("放样", key, "--样件")
        proof = out["回读"]["头坯"]
        check(proof["求值点"] == len(observed) and proof["含修前键"], "粗模修前键或点数不符")
        result["样件"] = out["样件"]
        report["样件回读"] = proof
    if render:

        def picture(*args):
            return run("放样", key, "--出图", "--灰模", *args)["图片"]

        angle = canonical([reference["观察角"]])
        result["四角度"] = picture(
            "--视角", canonical([[0, 0], reference["观察角"], [-90, 0], [-173, 12]])
        )
        result["雕刻前后"] = picture("--定窗", 0, -37, 150, 230, "--视角", angle, "--对照", raw_path)
        result["两路线"] = picture("--定窗", 0, -37, 136, 190, "--视角", angle, "--对照", publish(full))
        for name, angle in (("耳部", [-75, 4]), ("耳背", [-172, 16]), ("耳前", [-22, 5])):
            result[name] = picture(
                "--定窗", 72, 2, 133, 74, "--视角", canonical([angle]), "--对照", publish(legacy)
            )
    if live:
        check(
            task.loads == {0} and len(task.pids) == 1, "空场景或进程变化"
        )
        report.update(方式="空场景", 进程=next(iter(task.pids)), 已开档=next(iter(task.loads)))
    report.update(输出=result, 用时秒=round(perf_counter() - start, 3))
    path = CACHE / "head-check" / (digest(report)[:16] + ".json")
    check(not path.parent.is_symlink(), "复验目录不能为链接")
    path.parent.mkdir(exist_ok=True, parents=True)
    atomic(path, report)
    return dict(**result, 证据=str(path))
