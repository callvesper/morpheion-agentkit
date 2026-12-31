"""A folded, closed clamp with an offset slot in front of an independent target."""

import numpy as np

from morpheion_agentkit.cage import Cage
from morpheion_agentkit.pose import stamp, sparse
from morpheion_agentkit.core import check
from pose_accept import block


def example():
    c = Cage("夹片")
    x, y, z = np.meshgrid(
        np.arange(-9.0, 10.0), np.linspace(-0.36, 0.36, 7), [-2.4, -1.004, 1.004, 2.4], indexing="ij"
    )
    y = y - 0.62 * np.sign(z) * np.clip((x + 8) / 2.0, 0.0, 1.0)
    ids = c.add(np.stack((x, y, z), axis=-1)).reshape(x.shape)
    wall = {}
    for i in range(18):
        for j in range(6):
            for k in (0, 1, 2) if i == 0 else (0, 2):
                cell = ids[i : i + 2, j : j + 2, k : k + 2]
                for axis in range(3):
                    for side in range(2):
                        a, b, d, e = np.take(cell, side, axis=axis).ravel()
                        key = tuple(sorted((a, b, d, e)))
                        if key in wall:
                            wall.pop(key)
                        else:
                            wall[key] = [a, b, e, d]
    for cell in wall.values():
        c.face(cell)
    p, _, _, remap, _ = c.mesh()
    rear = block("挡块", [0.0, 4.0, 0.0])
    doc = dict(部件=[c.recipe()[0], rear.recipe()[0]])
    after = p.copy()
    after[:, 2] -= np.sign(p[:, 2]) * np.clip((p[:, 0] + 6.0) / 2, 0.0, 1.0)
    ctrl = dict(
        主件="夹片",
        来源=stamp(doc),
        形态={"夹合": {"夹片": sparse(p, after)}},
        转轴={},
        复测=[dict(名称="半合", 形态={"夹合": 0.5}), dict(名称="合拢", 形态={"夹合": 1.0})],
    )
    a, b = [remap[ids[6:13, :, i].T] for i in (1, 2)]
    check(min(a.min(), b.min()) >= 0, "片区丢失")
    request = dict(
        形态="夹合",
        部件="夹片",
        档位="合拢",
        上片=b.tolist(),
        下片=a.tolist(),
        角度=[[0, 0], [0, 0.4], [12, 0.1]],
        可动=np.r_[a.ravel(), b.ravel()].tolist(),
        步长mm=0.08,
        端距mm=0.4,
        限移mm=0.03,
        叠合mm=0.0015,
    )
    views = [
        dict(
            名称="窄口",
            部件="挡块",
            角度=[0, 0],
            姿势=["合拢"],
            范围mm=[-1.5, -0.06, 1.5, 0.06],
            格数=[150, 96],
        )
    ]
    return doc, ctrl, [request], views


def verify(quiet):
    from seam_cli import run
    from station import read_recipe

    doc, program, requests, views = example()
    trial, rc = run(doc, program, requests, views, True, quiet)
    check(rc == 0 and not trial["未过"] and trial["回位"], "夹片试件未回装")
    a, b = trial["原控"], trial["试算"]
    before = a["视窗"]["合拢"]["窄口"]
    after = b["视窗"]["合拢"]["窄口"]
    check(before["可见"] > 0 and after["状态"] == "遮挡" and not after["可见"], "未正确遮挡后件")
    check(a["合缝"][0]["开口列数"] > 0 and not b["合缝"][0]["开口列数"], "加密剖面仍有开口")
    check(
        stamp(read_recipe(trial["原控制"])) == stamp(program) == trial["原控制摘要"]
        and stamp(read_recipe(trial["控制"])) == trial["试算摘要"],
        "控件重放变化",
    )
    bad = [dict(views[0], 姿势=["半合"], 范围mm=[-2.0, -1.1, 2.0, 1.1])]
    rejected, code = run(doc, program, requests, bad, False, quiet)
    check(
        code == 2
        and "控制" not in rejected
        and rejected["进程"] == trial["进程"]
        and any(x.get("视窗") == "窄口" for x in rejected["未过"]),
        "误把半合当作全闭",
    )
    return dict(
        进程=trial["进程"],
        回位=True,
        已开档=0,
        合缝前露出=before["可见"],
        合缝后露出=after["可见"],
        修前开口列=a["合缝"][0]["开口列数"],
        修后开口列=b["合缝"][0]["开口列数"],
        半合未遮挡拒收=True,
        存储峰移mm=a["合缝"][0]["存储峰移mm"],
        原控一致=True,
    )
