"""Stand-alone numerical checks for material-pressure feedback. Uses explicit synthetic cases only."""

from morpheion_core import json_io as json
import numpy as np

from morpheion_core.bend_pack import lengths
from morpheion_core.core import check
from morpheion_core.hinge_case import KINDS, Study, example
from morpheion_core.jet import ease
from morpheion_core.stretch_relay import Relay, derivative, options

# Limit, area target and one-pass travel. The hinge limits are the original study limits.
CUES = {
    "斜指节": (0.55, 0.54, 0.18),
    "弯膝": (0.52, 0.53, 0.16),
    "屈肘": (0.55, 0.54, 0.18),
    "保留踝": (0.5, 0.5, 0.14),
}


def observations(study):
    points = []
    matrices = []
    for i, t in enumerate(study.case.angles):
        if study.layered:
            _, v, _, first, last = study.case.sample(t)
        else:
            v, first, last = study.raw_sample(i)
        points.append(v)
        matrices.append({"近端": first, "远端": last})
    return points, matrices


def compact(row):
    m = row["应变"]
    return dict(
        峰角度=row["最大折角"]["折角度"],
        超限边数=row["超限边数"],
        超额平方和=row["超额平方和"],
        最短伸缩=m["最短主伸缩"][0],
        最长伸缩=m["最长主伸缩"][0],
        半长受压mm2=m["压至半长以下原面积mm2"],
        半面积受压mm2=m["压至半面积以下原面积mm2"],
    )


def trial(kind, study, op, skin, poses, matrices):
    check(kind in CUES, "请选择独立铰接试片")
    relay = Relay(op)
    a = np.asarray(study.case.angles)
    j = len(a) // 2
    check(len(a) == len(poses) == len(matrices), "样本与时序不符")
    coeff = ease((a - a[j - 2]) / (a[j] - a[j - 2]))
    maps = [relay.transport(skin, matrices[j], m, float(c)) for c, m in zip(coeff, matrices, strict=True)]
    series = [(i, v, b) for i, (v, b) in enumerate(zip(poses, maps, strict=True), 1)]
    q = poses[j]
    seed, _ = op.solve(q)
    initial = relay.assess(seed, series)
    lo, ar, limit = CUES[kind]
    raw = relay.propose(seed, q, maps[j], dict(下限=lo, 面积下限=ar, 限移mm=limit), bound=1.5)
    changed = relay.propose(
        raw, poses[j - 1], maps[j - 1], dict(下限=0.523, 守住半长边界=True, 限移mm=0.06), bound=1.5
    )
    chosen, result = relay.select(seed, changed, series)
    local = skin.project(matrices[j], chosen, 3.0) if np.any(chosen) else np.zeros_like(chosen)
    max_error = 0.0
    for k, m in enumerate(matrices):
        actual = skin.move(m, local * coeff[k])
        predicted = relay.move(chosen, maps[k])
        max_error = max(max_error, float(lengths(actual - predicted).max()))
    check(max_error < 1.0e-7, "材料逆投影不同")
    rows = result["分帧"]
    before = compact(initial[j]["原姿"])
    old = compact(initial[j]["修正"])
    q_full = q.copy()
    q_full[op.ids] += relay.move(changed, maps[j])
    final = compact(rows[j]["修正"])
    check(all(row["修正"]["超限边数"] <= row["原姿"]["超限边数"] for row in rows), "回传增加超限边")
    if kind == "保留踝":
        check(not np.any(chosen) and old == before == final and result["比例"] == 0.0, "自然褶皱不该改动")
    else:
        check(
            final["最短伸缩"] > old["最短伸缩"]
            and final["峰角度"] < before["峰角度"]
            and final["超限边数"] <= before["超限边数"],
            "回传没有满足材料保护",
        )
        if kind in ("斜指节", "弯膝"):
            check(
                result["拦截"] and 0.0 < result["比例"] < 1.0 and final["半长受压mm2"] < old["半长受压mm2"],
                "未复现压力和折角取舍",
            )
    if kind == "斜指节":
        check(float(lengths(raw - changed).max()) > 0.0001, "过渡姿没有参与校准")
    report = dict(
        帧数=len(a),
        保护点数=len(study.case.frozen),
        原姿=before,
        仅折角=old,
        未筛选回传=compact(op.read(q_full)),
        已筛选回传=final,
        回传比例=result["比例"],
        尝试次数=result["试算次数"],
        拦截=result["拦截"],
        独立过渡回传量mm=float(lengths(raw - changed).max()),
        投影误差mm=max_error,
        通用逐帧复核数=len(rows),
        峰差mm=max(r["最大移动mm"] for r in rows),
    )
    return chosen, local, coeff, maps, report


def gradient_test():
    q = np.array([[[1.6, -2.0, 0.4], [4.0, 1.0, 0.8], [-0.4, 2.0, 0.3]]])
    m = np.array([[[0.41, -0.12], [0.0, 0.23]]])

    def value(p, area):
        f = (p[:, 1:] - p[:, :1]).transpose(0, 2, 1) @ m
        s = np.linalg.svd(f, compute_uv=False)
        return float(s[0, 0] * s[0, 1] if area else s[0, 1])

    errors = []
    for mode in (False, True):
        g = derivative(q, m, area=mode)
        check(float(abs(g.sum(1)).max()) < 1.0e-12, "梯度破坏平移不变性")
        for j in range(9):
            delta = np.zeros_like(q)
            delta.flat[j] = 1.0e-6
            numeric = (value(q + delta, mode) - value(q - delta, mode)) / 2.0e-6
            errors.append(abs(float(g.flat[j]) - numeric))
    p = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
    same = derivative(p, np.eye(2)[None, :])
    check(
        np.allclose(
            same, 0.5 * np.array([[[-1.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]]), atol=1.0e-10
        ),
        "等向压缩产生了偏置",
    )
    check(max(errors) < 1.0e-7, "解析梯度与中心差分不一致")
    return max(errors)


def invalid():
    study = Study(example("斜指节"))
    op = study.op
    full = Relay(op)
    mask = np.ones(len(op.ids))
    mask[::2] = 0.0
    relay = Relay(op, mobility=mask)
    q = study.raw_sample(7)[0]
    zero = np.zeros((len(op.ids), 3))
    current = q.copy()
    moved = zero.copy()
    moved[0, 2] = 0.04
    q_bad = q.copy()
    q_bad[op.ids[0]] += moved[0]
    tests = []

    def caught(label, fn):
        try:
            fn()
        except ValueError:
            tests.append(label)
            return
        raise ValueError("未拦截 " + label)

    caught("无活动点", lambda: Relay(op, mobility=mask * 0.0))
    caught("负权重", lambda: Relay(op, mobility=-mask))
    caught("形态移动保护点", lambda: relay.move(moved))
    caught("求值移动保护点", lambda: relay.confirm(q, q_bad, 1))
    caught("位移错误维数", lambda: full.move(zero.T))
    caught("异常映射", lambda: full.move(zero, np.full((len(op.ids), 3, 3), np.nan)))
    caught("无样本", lambda: full.assess(zero, []))
    caught("未知参数", lambda: options({"文件": None}))
    caught("越界轮数", lambda: options(dict(迭代=97)))
    caught("半长设置", lambda: options(dict(守住半长边界=True, 下限=0.4)))
    caught("退化三角", lambda: derivative(np.zeros((1, 3, 3)), np.eye(2)[None, :]))
    check(not full.propose(zero, q, settings=dict(迭代=0)).any(), "零轮仍有位移")
    check(not full.propose(zero, q, np.zeros((len(op.ids), 3, 3))).any(), "零系数仍有位移")
    d = relay.propose(zero, q, settings=dict(下限=0.46, 限移mm=0.04), bound=0.025)
    check(
        np.array_equal(q, current)
        and not np.any(d[mask == 0])
        and np.all(lengths(d) <= relay.weight * 0.025 + 1.0e-10),
        "保护、输入或限移异常",
    )
    return tests


def run():
    results = {}
    for kind in KINDS:
        study = Study(example(kind))
        results[kind] = trial(kind, study, study.op, study.skin, *observations(study))[-1]
    return dict(梯度差分峰差=gradient_test(), 异常拦截=invalid(), 独立试片=results)


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, allow_nan=False))
