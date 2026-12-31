"""Synthetic edge, pressure, covariance and cold read-back checks without character inputs."""

import numpy as np

from morpheion_agentkit.bend_pack import lengths
from morpheion_agentkit.core import check
from morpheion_agentkit.hinge import Hinge, options
from morpheion_agentkit.hinge_case import KINDS, Study, example


def edge(angle):
    t = np.radians(angle)
    return np.array(
        [[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [1.0, 8.0, 0.0], [2.0, -8.0 * np.cos(t), -8.0 * np.sin(t)]]
    )


def run():
    f = np.array([[0, 1, 2], [1, 0, 3]])
    p = edge(0.0)
    q = edge(74.0)
    settings = dict(折角度=26.0, 原折余量度=7.0, 限移mm=1.1, 应变配比=0.0)
    a = Hinge(p, f, np.arange(4), settings, protected=[0, 1, 2])
    check(a.ids.tolist() == [3] and a.edges.tolist() == [[0, 1]], "选点、保护或共享边识别异常")
    d, log = a.solve(q, detail=1)
    check(np.array_equal(q, edge(74.0)) and len(d) == 1 and np.isfinite(d).all(), "原输入被改动")
    check(
        0.0 < lengths(d).max() <= 1.100001
        and abs(log["原姿"]["最大折角"]["折角度"] - 74.0) < 1.0e-9
        and log["修正"]["最大折角"]["折角度"] < 70.0,
        "已知折角没有改善",
    )
    check(np.array_equal(a.solve(p)[0], np.zeros_like(d)), "静止产生改动")
    preserved = Hinge(edge(74.0), f, np.arange(4), settings)
    check(not preserved.solve(edge(79.0))[0].any(), "原始自然折角被误修")
    zero = Hinge(p, f, [3], dict(settings, 迭代=0))
    check(not zero.solve(q)[0].any(), "关闭迭代后仍有变化")
    rotation = np.array([[0.8, -0.6, 0.0], [0.6, 0.8, 0.0], [0.0, 0.0, 1.0]])

    def rigid(x):
        return x @ rotation.T + [11.0, -17.0, 63.0]

    other = Hinge(rigid(p), f, [3], settings)
    check(lengths(other.solve(rigid(q))[0] - d @ rotation.T).max() < 1.0e-9, "刚体变换改变了求解")
    weak = Hinge(p, f, [3], settings, influence=[0.25])
    check(lengths(weak.solve(q)[0]).max() <= 0.275001, "影响权越界")
    errors = []

    def rejects(name, fn):
        try:
            fn()
        except ValueError:
            errors.append(name)
            return
        raise ValueError("未拦截 " + name)

    rejects("同向共边", lambda: Hinge(p, [[0, 1, 2], [0, 1, 3]], [0]))
    rejects("非流形", lambda: Hinge(p, np.vstack([f, f[0]]), [2]))
    rejects("全部保护", lambda: Hinge(p, f, [0], protected=[0]))
    rejects("输入顺序", lambda: Hinge(p, f, [1, 0]))
    rejects("负权重", lambda: Hinge(p, f, [1], influence=[-0.5]))
    rejects("退化面", lambda: Hinge(p, [[0, 0, 1], [1, 0, 3]], [0]))
    rejects("单片无邻边", lambda: Hinge(p, f[:1], [0]))
    rejects("无穷坐标", lambda: a.solve(np.full_like(q, np.inf)))
    rejects("完全折返", lambda: a.solve(edge(180.0)))
    rejects("迭代越界", lambda: options(dict(迭代=97)))
    rejects("异常步长", lambda: options(dict(步长=0.35, 应变配比=6.0)))
    rejects("未知项", lambda: options(dict(文件="")))
    folded = np.concatenate([p, p + [30.0, 0.0, 0.0]])
    pair = Hinge(folded, np.concatenate([f, f + 4]), [3, 7], settings)
    old_pose = folded.copy()
    old_pose[:4] = q
    new_pose = old_pose.copy()
    new_pose[4:] = edge(61.0) + [30.0, 0.0, 0.0]
    old = pair.read(old_pose)
    check(pair.read(new_pose)["最大折角"] == old["最大折角"], "同峰不同边的反例未成立")
    pair.confirm(old, old_pose, 1)
    rejects("同峰多折", lambda: pair.confirm(old, new_pose, 2))
    squeezed = old_pose.copy()
    squeezed[7, 1] *= 0.24
    rejects("同峰压缩", lambda: pair.confirm(old, squeezed, 3))
    raw = example("斜指节")
    raw["材料"]["参数"]["限移mm"] = 0.01
    check(Study(raw).sample(7)[-1]["比例"] > 0.0, "未使用受压垫层时不应调用其求解器")
    rows = {}
    for kind in KINDS:
        trial = Study(example(kind))
        result = trial.study(detail=True)
        before = result["原折角峰度"]
        after = result["新折角峰度"]
        check(result["相对翻面数"] == 0 and result["保护峰差mm"] == 0.0, "移动保护点或相对翻面")
        if kind == "保留踝":
            check(
                before == after and not result["发生修正帧"] and not result["材料"]["形态数"],
                "自然变化被写入形态",
            )
        else:
            check(before > after and result["材料"]["形态数"] > 0, "试片未改善 " + kind)
        for row in result["分帧"]:
            old, new = row["原姿"], row["修正"]
            check(
                old["超额平方和"] >= new["超额平方和"]
                and all(old[k] >= new[k] for k in ("超限边数", "超过60度", "超过100度")),
                "折角迁移或超额总量上升",
            )
            for k in ("压至半长以下原面积mm2", "压至半面积以下原面积mm2"):
                check(old["应变"][k] >= new["应变"][k] - 1.0e-7, "严重压缩面积增加")
        rows[kind] = dict(
            帧数=result["帧数"],
            峰值度=[before, after],
            键数=result["材料"]["形态数"],
            保护点数=len(trial.case.frozen),
            最大移动mm=result["最大移动mm"],
        )
    return dict(
        已知折角度=[74.0, log["修正"]["最大折角"]["折角度"]],
        异常拦截=errors,
        试片=rows,
        自然折角保留=True,
        静止与零轮=True,
        限移和保护=True,
        刚体等变=True,
    )


def verify():
    from hinge_cli import command

    values = {}
    for kind in KINDS:
        data, code = command(["--示例", kind, "--工程"])
        repeated, other = command([data["配方"], "--工程"])
        row = data["冷开"]
        check(
            not code
            and not other
            and repeated["复用"]
            and row == repeated["冷开"]
            and row["写入"] == (kind != "保留踝")
            and row["撤回一致"]
            and row["保护峰差mm"] == 0.0
            and np.allclose(row["原新峰度"], [data["原折角峰度"], data["新折角峰度"]], rtol=0.0, atol=0.02),
            kind + " 复开、受压峰或撤回失败",
        )
        values[kind] = {name: data[name] for name in ("工程", "配方", "回读记录", "冷开")}
    return dict(折角复验=values, 复用一致=True)


def desktop():
    from adaptive_desktop import run as start

    return start(
        review=("折角", example("弯膝"), ("折角设置", "折角诊断", "折角追加", "单撤折角", "受压回传"))
    )
