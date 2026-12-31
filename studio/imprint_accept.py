"""Depth pin, explicit UV seam, shape keys and protected surroundings on a closed cushion."""

from morpheion_agentkit.core import check
from morpheion_agentkit.function_mesh import pack, unpack
from morpheion_agentkit.pose import stamp
from imprint_cli import run
from loft_payload import read
from pose_accept import paired_example
import numpy as np


def example(clearance=2.0):
    doc, control, _ = paired_example(clearance)
    shape = doc["部件"][0]["形体"]
    meta, p, faces = unpack(shape["函数面"])
    # Per-face islands intentionally give different UVs to shared points.
    n = int(faces[:, 0].sum())
    uv = np.arange(2 * n, dtype="<f4").reshape(n, 2) / (2 * n)
    shape["函数面"] = pack(dict(meta, 角点数=n), p.tobytes() + faces.tobytes() + uv.astype("<f4").tobytes())
    control = dict(control, 来源=stamp(doc))
    op = dict(
        精修="散点纵深",
        定位=220,
        保护=[220],
        半径=8,
        深度场=dict(
            视向="Z", 深度窗=[-3, -1], 支撑=[7, 7], 落点=[[0, 0, 0], [2, 0, 0.03], [4, 0, 0.013]], 镜像=True
        ),
        保持体量=True,
    )
    return doc, control, [op, "撤回", "恢复"]


def verify(quiet=True):
    doc, program, ops = example()
    gauge = dict(
        名称="上弧",
        行=list(range(-6, 7)),
        角度=[0, 0],
        侧="右",
        范围mm=[[-9, -0.1, -1], [9, 0.1, 1]],
        转屏度=90,
        读转角=True,
        姿势=["静止", "全开"],
        限移mm=0.04,
    )
    result, rc = run(doc, program, ops, contours=[gauge], verbose=True, quiet=quiet)
    check(not rc and result["角点UV数"] and abs(result["净扫量mm3"]) < 1.0e-7, "定形体量或 UV 不符")
    for key, obj in (("原配方", doc), ("原控制", program)):
        check(read(result[key + "摘要"]) == obj, "撤回配方不一致")
    baked = read(result["试配方摘要"])
    ctrl = read(result["试控制摘要"])
    original = unpack(doc["部件"][0]["形体"]["函数面"], corners=True)
    _, a, t, u = unpack(baked["部件"][0]["形体"]["函数面"], corners=True)
    check(
        np.array_equal(a[220], original[1][220])
        and np.array_equal(t, original[2])
        and np.array_equal(u, original[3]),
        "保护点或角点发生变化",
    )
    check(ctrl == dict(program, 来源=stamp(baked)) and result["试样"]["复测档数"] == 3, "控制或档位变化")
    check(
        a[222, 2] > 0.005 and abs(a[222, 2] - a[218, 2]) < 1.0e-7 and a[-1, 2] == -5,
        "双侧控制不对称或误带背面",
    )
    check(
        result["轮廓"].keys() == {"静止", "全开"}
        and all(
            0.01 < x["上弧"]["峰移mm"] < 0.04 and not x["上弧"]["缺测行"] for x in result["轮廓"].values()
        ),
        "轮廓读数变化",
    )
    rejected, rc = run(doc, program, ops, contours=[dict(gauge, 限移mm=0.001)], quiet=quiet)
    check(
        rc == 2
        and rejected["进程"] == result["进程"]
        and len(rejected["未过"]) == 2
        and "配方" not in rejected
        and "控制" not in rejected,
        "限移超差仍返回试样",
    )
    result.update(超限拒收=True, 实测轮廓档=len(result["轮廓"]))
    return {
        k: result[k]
        for k in (
            "进程",
            "已开档",
            "回位",
            "角点UV数",
            "影响点",
            "逐档笔外一致",
            "逐档面序与UV一致",
            "实测轮廓档",
            "超限拒收",
            "重放一致",
            "撤回恢复一致",
            "累计峰移mm",
            "净扫量mm3",
        )
    }
