"""Regression cases for a welded ear, material transfer, and named face controls."""

import numpy as np

from morpheion_agentkit.core import check
from cpp_runner import generate
from loft_payload import publish
from sculpt_cli import current, recall
from shape_check import diagnose, gauges
from morpheion_agentkit.atelier import change
from morpheion_agentkit.projection import rays
from morpheion_agentkit.surface import hinges


def pressed_snapshot(pressed, initial):
    """Test-only observation. No repair is allowed to see the dent brush.

    Retain the sampling metadata for the original C++ grid. Bind this
    snapshot to its own data hash so no source can replay its history.
    """
    import copy
    from hashlib import sha256

    from morpheion_agentkit.atelier import component
    from morpheion_agentkit.function_mesh import pack, unpack

    frozen = copy.deepcopy(pressed)
    shape = component(frozen)["形体"]
    shape.pop("修形")
    source, _, _ = unpack(shape["函数面"])
    data = initial["底面"]["v"].astype("<f8").tobytes()
    source.update(源摘要=sha256(data).hexdigest(), 参数=dict(粗模=1, 肖像=1, 成形试验观测=1))
    shape["函数面"] = pack(source, data)
    return frozen


def recovery_trials(recipe, mesh, observed, density, zones, limits, measured):
    """Press a material brush on the sculpted face, then give the solver only a point grid.

    Keep the clean sculpt exclusively for scoring. The two scalp cutouts
    are excluded from the reconstruction and both pinnae must be stationary.
    """
    from head_score import compare, hits
    from region_cli import chart, exclude_roots, opposite
    from region_scan import retest, scan

    reference = chart(mesh, observed)
    grid = reference["函数网格"]
    nu, nv = grid["格数"]
    keep = mesh["保留点"]
    protected = exclude_roots(mesh, zones)
    angle = limits["邻区新增折角度"][density - 1]
    out = {}
    for label, u, v in (("颏侧", 0.458, 0.335), ("耳后", 0.879, 0.476)):
        uv = [round(u * nu) / nu, round(v * nv) / nv]
        stamp = dict(半径=9.5, 控点=[dict(定位=dict(UV=uv), 法向=-0.35)])
        pressed = change(recipe, None, [("加笔", stamp)])
        # The coarse behind-ear dent must trigger the ordinary brush guard.
        # No warning is permitted on the clean, frozen or repaired object.
        expected = (
            ["头坯 第2笔 过渡增角超过身体预筛线 3°，复看原峰及邻区"]
            if label == "耳后" and density == 1
            else []
        )
        original, pressed_points, pressed_faces, fixture = measured(
            pressed, expected_fixture_warnings=expected
        )
        damaged = pressed_snapshot(pressed, original)
        initial, p, f, _ = measured(damaged)
        check(
            np.array_equal(p, pressed_points) and np.array_equal(f, pressed_faces),
            label + "压痕观测与原试件的点位或拓扑不一致",
        )
        before = chart(initial, p)
        index = scan(before["v"], grid, protected)
        check(index["区数"] == 1, label + "新压痕漏检或误报")
        first = index["候选"][0]
        pen, stats, _, trials = opposite(before, first, protected, angle)
        repaired = change(damaged, None, [("加笔", pen)])
        result, q, _, proof = measured(repaired)
        for obj, points in ((initial, p), (result, q)):
            check(np.array_equal(obj["保留点"], keep), "耳根材料点发生变化")
            check(np.array_equal(points[len(keep) :], observed[len(keep) :]), "成形盲修连带耳廓")
        after = chart(result, q)["v"]
        found, review = retest(before["v"], after, grid, pen, stats, first)
        locate = hits(
            grid,
            reference["v"],
            index,
            dict(中心U=uv[0], 中心V=uv[1]),
            limits["定位上限mm"][density - 1],
        )
        score = compare(
            grid, reference["v"], before["v"], after, reference["f"], pen, stats, limits, density
        )
        check(
            locate["命中"] and not found["区数"] and not review["需复核"] and score["通过"],
            label + "新压痕定位、复扫或几何误差超限 " + str(score["未过"]),
        )
        out[label] = dict(
            试验笔=stamp,
            注入时回装提示=fixture.get("提示", []),
            观测摘要=damaged["部件"][0]["形体"]["函数面"]["摘要"],
            观测最大差mm=float(np.max(abs(p - pressed_points))),
            定位=locate,
            候选=first,
            试窗=trials,
            重建笔=pen,
            复测=score,
            修后区数=found["区数"],
            双耳最大差mm=float(np.max(abs(q[len(keep) :] - observed[len(keep) :]))),
            回读点数=len(q),
            回装=bool(proof),
        )
    return out


def ear_trial(recipe, mesh, p, tri, measured):
    ears = mesh["函数网格"]["耳廓"]
    # A mirrored pinna has reversed face winding and needs its own UV orientation.
    length = np.array([len(f) for f in mesh["faces"]])
    ends = length.cumsum() - 1
    uv = mesh["uv"].astype("f").astype(float)
    nxt = np.arange(len(uv)) + 1
    nxt[ends] -= length
    area = np.add.reduceat(uv[:, 0] * uv[nxt, 1] - uv[:, 1] * uv[nxt, 0], np.r_[0, ends[:-1] + 1])
    check(area.min() > 1e-9, "耳廓或头面 UV 方向错误或退化")
    first = ears[0]["首点"]
    distance = np.ones(len(p))
    distance[first:] = 0
    for ear in ears:
        distance[ear["根环"]] = 0
    before = hinges(p, p, tri, distance, 0.5, 0.75)
    peak = before["内区"]["现峰"]["前后角度"][0]
    check(peak < 70, "耳根或耳廓急折")
    # Do not hide a crease on the scalp behind the intentionally curved rim.
    region = np.zeros(len(p), bool)
    for ear in ears:
        region[ear["根环"]] = True
        region[ear["首点"] : ear["接区末点"] + 1] = True
    seam = hinges(p, p, tri, ~region, 0.5, 0.75)["内区"]
    seam_peak = seam["现峰"]["前后角度"][0]
    edges = tri[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    a, b = edges[region[edges].all(1)].T
    span = float(np.max(np.linalg.norm(p[a] - p[b], axis=1)))
    check(span < 9 and seam_peak < 12, "头侧至耳根的跨边过长或折角过大")
    i = ears[1]["落点"]["耳轮"]
    brush = dict(控点=[dict(定位=i, 位移=[-0.08, 0, 0])], 半径=4.0)
    trial = change(recipe, None, [("加笔", brush)])
    _, q, faces, _ = measured(trial)
    move = q - p
    point_error = float(np.linalg.norm(move[i] - [-0.08, 0, 0]))
    drift = float(np.linalg.norm(move[: ears[1]["首点"]], axis=1).max())
    check(max(point_error, drift) < 5e-5, "成形小笔目标、头面或对侧耳位移偏离")
    review = diagnose(q, faces, gauges("耳廓"), trial["部件"][0]["形体"])
    check(all(t["通过"] for t in review.values()), "单侧局部笔破坏了耳廓")
    # Re-test every incident triangle pair in the original physical window.
    window = hinges(p, q, tri, np.linalg.norm(p - p[i], axis=1), 2.8, 4)
    increase = {k: v["最大增角度"] for k, v in window.items()}
    check(set(increase) == {"内区", "邻区"} and max(increase.values()) <= 3, "耳部小笔邻区超线")
    return dict(
        原最大折角度=peak,
        耳根接区=dict(最长边mm=round(span, 5), 最大折角度=seam_peak, 边数=seam["边数"]),
        点号=i,
        实移mm=move[i].round(7).tolist(),
        内外最大增角度=increase,
        头面及对侧最大差mm=drift,
    )


def eye_line(p, tri, pen):
    """Difference noise on a fixed 1.5 mm half-span along the upper eyelid."""
    path = np.array(next(l for l in pen["雕刻"] if l["名称"] == "上睑")["笔"][0]["线"])
    x = np.arange(21, 48.5, 0.25)
    z = np.interp(x, path[:, 0], path[:, 1])
    out = []
    for sign in (1, -1):
        xy = np.column_stack((np.tile(sign * x, 3), np.r_[z - 1.5, z, z + 1.5]))
        h = rays(p, tri, "-Y", xy).reshape(3, -1)
        depths = h[[0, 2]].mean(0) - h[1]
        noise = float(np.diff(depths).std())
        check(
            np.isfinite(h).all() and 0.3 < depths.mean() < 1 and noise < 0.045,
            "上睑局部起伏或差分波动超限",
        )
        out.append(dict(平均沟深mm=round(float(depths.mean()), 6), 相邻差标准差mm=round(noise, 6)))
    return out


def landmarks(pen):
    layers = {l["名称"]: l for l in pen["雕刻"]}
    eye, mouth = [layers[name]["笔"][0]["线"] for name in ("上睑", "唇缝")]
    return np.array(
        [
            eye[0][0] + eye[-1][0],
            eye[-1][0] - eye[0][0],
            eye[-1][1] - eye[0][1],
            mouth[-1][0] - mouth[0][0],
            (mouth[-1][1] + mouth[0][1]) / 2,
            2 * layers["鼻翼"]["落点"][0],
        ]
    )


def exercise_controls(d, task, base, key, protected, edit, run, measured, observed):
    options = dict(眼距=2, 眼宽=2, 眼尾=0.8, 口宽=2, 嘴角=0.6, 鼻宽=1)
    grouped = edit(key, *(word for name, v in options.items() for word in ("--" + name, str(v))))
    changed = recall(grouped["雕刻码"])[0]
    delta = landmarks(current(changed)) - landmarks(current(recall(key)[0]))
    check(np.max(abs(delta - list(options.values()))) < 1e-6 and grouped["联动层"] == 12, "五官联动偏离")
    _, q, _, _ = measured(changed)
    motion = np.linalg.norm(q - observed, axis=1)
    still = observed[:, 1] >= 0
    check(motion[still].max() < 5e-5 and motion.max() > 0.05, "联动未生效或影响头后区")
    out = dict(
        笔触联动mm=dict(zip(options, delta.round(6).tolist())),
        联动码=grouped["雕刻码"],
        后侧最大差mm=round(float(motion[still].max()), 7),
        求值点最大移量mm=round(float(motion.max()), 5),
    )
    ears = edit(key, "--耳高", "2", "--耳倾", "3", "--耳展", "-2")
    check(run("雕刻", ears["雕刻码"], "--撤")["雕刻码"] == key, "耳形撤回异常")
    out["调耳"] = ears["雕刻码"]
    for name, params, density, source in [
        ("同档宽脸", dict(下颌宽度系数=1.06, 颧弓增宽=7.8, 下颊增宽=12.8), d, key),
        ("跨档偏侧", dict(下颌宽度系数=1.05, 颧弓增宽=4.3, 偏侧=-1.1, 下颊增宽=9.8), 3 - d, protected),
    ]:
        target = generate(task.code, dict(base, **params), density)[0]
        blank, vertices, faces, _ = measured(target)
        checks = [s for s in gauges("头面") if "颞侧" in s["名称"]]
        for lo, hi in ((136, 175), (120, 160), (120, 180)):
            lines = [dict(s, 线=[[y, lo, y, hi] for y in (-53, -39, -28)]) for s in checks]
            result = diagnose(vertices, faces, lines)
            check(all(t["通过"] for t in result.values()), "粗坯太阳穴或邻区凹陷")
        new = edit(source, "--换坯", publish(target))
        data = new["换坯"]
        check(
            data["原位偏差mm"] > 1
            and data["复核点"] >= 328
            and max(data["随形偏差mm"], data["随形回投差mm"]) < 0.05,
            "换坯落点或独立复核偏离",
        )
        if source == protected:
            check("护片点" in new and "目标最大差mm" in new, "换坯丢失保护或目标")
        check(run("雕刻", new["雕刻码"], "--撤")["雕刻码"] == source, "换坯撤回异常")
        out[name] = new
    return out
