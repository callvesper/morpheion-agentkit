"""Mechanical dimensional standards for two independent movable blocks."""

from morpheion_agentkit.pose import stamp
from pose_accept import example as blocks


def example():
    doc, ctrl = blocks()
    spec = dict(
        来源=stamp(doc),
        选区=dict(方块=dict(部件="甲"), 邻块=dict(部件="乙"), 端面=dict(部件="甲", 面组=["端面"])),
        标志=dict(
            甲左=dict(选区="端面", 点集=[0, 1, 2, 3]),
            甲右=dict(选区="端面", 点集=[4, 5, 6, 7]),
            乙心=dict(选区="邻块", 点集=list(range(8))),
            角一=dict(选区="方块", 点=0),
            角二=dict(选区="方块", 点=2),
            角三=dict(选区="方块", 点=3),
            上缘=dict(选区="方块", 极向=[0, 0, 1]),
        ),
        量距=dict(长度=dict(两点=["甲左", "甲右"]), 间排=dict(两点=["甲右", "乙心"], 方向=[1, 0, 0])),
        比例=dict(长比距=dict(两距=["长度", "间排"])),
        夹角=dict(方角=dict(三点=["角一", "角二", "角三"], 范围度=[89.999, 90.001])),
        围量=dict(中截=dict(选区="方块", 过点=[0, 0, 0], 法向=[0, 0, 1], 横向=[1, 0, 0])),
        体量=dict(甲=dict(部件="甲"), 乙=dict(部件="乙")),
        贴合=dict(间隙=dict(双方=["方块", "邻块"], 范围mm=[2, 3.1])),
    )
    return doc, spec, ctrl


def socket():
    from pose_accept import block
    from morpheion_agentkit.pose import sparse
    import numpy as np

    a, b = block("滑块", [0.0, 0.0, 0.0]), block("座", [5.0, 0.0, 0.0])
    p = np.array(a.points) * [1.0, 0.6, 0.6]
    q = np.array(b.points)
    a.points = p.tolist()
    doc = dict(部件=[x.recipe()[0] for x in (a, b)])
    ctrl = dict(
        来源=stamp(doc),
        主件="滑块",
        转轴={},
        形态={"开合": {"滑块": sparse(p, p * [1.2, 1.0, 1.0]), "座": sparse(q, q + [-0.6, 0, 0])}},
        复测=[dict(名称="开合", 形态={"开合": 1.0})],
    )
    request = dict(
        来源=stamp(doc),
        操作=[
            dict(
                部件="滑块",
                目标件="座",
                目标面组=["端面"],
                方向=[1, 0, 0],
                权重=[[4, 8, 1.0]],
                保护=[0, 1, 2, 3],
                响应=["开合"],
                保留mm=0.16,
                实距范围mm=[0.159, 0.161],
                限移mm=3.0,
            )
        ],
    )
    return doc, ctrl, request


def verify(quiet=True, photos=False):
    from copy import deepcopy
    from pathlib import Path
    from morpheion_agentkit.core import check
    from measure_cli import run
    from seat_cli import fit
    from loft_payload import read
    from multiview_cli import scanlines, run as render

    data = example()
    raw, rc = run(*data, verbose=True, quiet=quiet)
    pid = raw["进程"]
    rest, half, mixed = raw["分档"]

    def close(x, y):
        return abs(x - y) < 1.0e-5

    check(
        not rc
        and all(close(v["夹角度"]["方角"], 90.0) for v in raw["分档"])
        and close(rest["体量"]["甲"]["体积mm3"], 8.0)
        and close(half["体量"]["甲"]["体积mm3"], 9.6)
        and close(mixed["体量"]["乙"]["体积mm3"], 8.56)
        and close(rest["比例"]["长比距"], 0.5)
        and close(half["围量"]["中截"]["周长mm"], 8.8)
        and close(rest["贴合"]["间隙"]["间距mm"], 3.0),
        "量体实测与机械尺寸不一致",
    )
    too_close = deepcopy(data[1])
    too_close["贴合"]["间隙"]["范围mm"] = [2.95, 3.05]
    bad, rc = run(data[0], too_close, data[2], quiet=quiet)
    check(
        rc == 2 and [r["名称"] for r in bad["未过"]] == ["半开", "组合"] and bad["进程"] == pid,
        "中间姿势的量体超限未被发现",
    )
    doc, ctrl, request = socket()
    r, rc = fit(doc, ctrl, request, steps=4, quiet=quiet, verbose=True)
    check(
        not rc
        and pid == r["进程"]
        and r["逐档区外不变"]
        and r["复测档数"] == 5
        and all(close(f["间距mm"]["滑块"][1], 0.16) for f in r["分档"])
        and all(read(Path(r[k]).stem) == value for k, value in [("原配方", doc), ("原控制", ctrl)]),
        "跟随贴合或原件回读失败",
    )
    cold = deepcopy(request)
    del cold["操作"][0]["响应"]
    rejected, rc = fit(doc, ctrl, cold, steps=4, quiet=quiet, verbose=True)
    check(
        rc == 2
        and pid == rejected["进程"]
        and rejected["回位"]
        and not {"配方", "控制"}.intersection(rejected)
        and any(reason["项目"] == "部件交叉" for row in rejected["未过"] for reason in row["原因"]),
        "未拦截只贴静止的越界动作",
    )
    result = dict(
        进程=pid,
        回位=True,
        已开档=0,
        静止体积mm3=rest["体量"]["甲"]["体积mm3"],
        中间周长mm=half["围量"]["中截"]["周长mm"],
        贴合档数=r["复测档数"],
        首次拒收档=rejected["未过"][0]["名称"],
        区外不变=True,
        未跟随拒收=True,
        已取回原件=True,
    )
    from skin_accept import demo
    from morpheion_agentkit.skinfield import Binding, migrate

    pad, bones = demo()
    _, passed, _ = migrate(pad, Binding(pad.source, pad.program, bones))
    gauges = dict(
        来源=stamp(pad.after),
        选区=dict(样件=dict(部件=pad.name)),
        姿势=["静止", "复合"],
        标志=dict(第一点=dict(选区="样件", 点=0), 末点=dict(选区="样件", 点=passed.count - 1)),
        量距=dict(跨距=dict(两点=["第一点", "末点"])),
    )
    gauge, rc = run(pad.after, gauges, pad.control, passed.raw, pad.transfer.to_data())
    check(
        rc == 0
        and gauge["进程"] == pid
        and gauge["回位"]
        and abs(gauge["分档"][0]["量距mm"]["跨距"] - gauge["分档"][1]["量距mm"]["跨距"]) > 0.001,
        "骨架量体回读错误",
    )
    result["骨架随面量体"] = True
    if photos:
        shots = [dict(名称="全景", 角度=[-90, 0], 中心mm=[0, 0, 0], 画宽mm=4, 尺寸=[320, 320])]
        shots.append(dict(shots[0], 名称="剖开", 剖面mm=-0.6))
        proof = render(data[0], shots, data[2], True)
        a, b = proof["视图"]
        check(
            a["求值摘要"] == b["求值摘要"] == rest["求值摘要"]
            and a["机位矩阵"] == b["机位矩阵"]
            and abs(b["剖面回读mm"] + 0.6) < 0.005
            and len(set(scanlines(Path(x)) for x in proof["图片"].values())) == 2,
            "剖面未切换或改变了求值",
        )
        result.update(剖面回读mm=b["剖面回读mm"], 几何不变=True, 剖面不同=True)
    return result


def desktop():
    from adaptive_desktop import run
    from measure_cli import run as measure
    from morpheion_agentkit.core import check

    doc, request, ctrl = example()
    report, rc = measure(doc, request, ctrl, verbose=True)
    check(rc == 0, "量体桌面输入实测失败")
    return run(
        review=("量体", dict(配方=doc, 控制=ctrl, 实测=report), ("空栏", "最近点", "截面", "标志", "半开"))
    )
