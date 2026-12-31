"""Anonymous specimens for paired density and action checks."""

import json
from pathlib import Path

import numpy as np
from morpheion_agentkit.cage import direct
from morpheion_agentkit.core import check
from morpheion_agentkit.routes import canonical


def grid(cols=13, rows=13, skew=0.18):
    x, y = np.meshgrid(np.arange(cols) - cols // 2, np.arange(rows) - rows // 2)
    x = x + skew * y
    z = 0.016 * x * x - 0.023 * y * y + 0.003 * x * y
    p = np.column_stack((x.ravel(), y.ravel(), z.ravel()))
    f = []
    for j in range(rows - 1):
        for i in range(cols - 1):
            a = j * cols + i
            f.append([a, a + 1, a + 1 + cols, a + cols])
    uv = np.column_stack((np.tile(np.linspace(0, 1, cols), rows), np.repeat(np.linspace(0, 1, rows), cols)))
    return dict(部件=[dict(名称="弧片", 光滑=True, 形体=dict(函数面=direct(p, f, uv=uv[np.ravel(f)])))])


def strip():
    p = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 2, 0]], float)
    f = [[0, 1, 3], [1, 2, 3]]
    return dict(部件=[dict(名称="斜片", 形体=dict(函数面=direct(p, f, uv=p[np.ravel(f), :2] / 2)))])


def example(kind="细分"):
    if kind in ("迁移", "段中", "多级", "局部环切"):
        from pose_accept import paired_example
        from morpheion_agentkit.blend_curves import fit
        from morpheion_agentkit.function_mesh import unpack

        doc, control, pen = paired_example()
        base = unpack(doc["部件"][0]["形体"]["函数面"])[1]
        profile = np.maximum(0, 1 - (base[:, :2] ** 2).sum(1) / 64) ** 3
        profile[-1] = 0

        def move(u):
            if kind=="段中":
                # The largest displacement occurs at u=11/16, strictly between equal quarter steps.
                return base+profile[:,None]*np.array([0.,0.,.25*u+(2/3)*u*(1-u)])
            return base + profile[:, None] * np.array([0.0, 0.18 * u * (1 - u), 0.25 * u])

        control["弧线补形"] = [fit("软垫", ["顶起"], base, control["形态"], move, degree=2)]
        ops = [dict(操作="细分", 定位=220, 半径=4.5, 保面=True)]
        if kind == "局部环切":
            ops = [dict(操作=kind, 边=[220, 221], 两侧步数=[3, 4], 比例=0.38, 保面=True)]
        if kind == "多级":
            ops.append(dict(操作="细分", 定位=515, 半径=0.7, 保面=True))
        if kind=="段中":
            control["复测"]=[dict(名称="全开",形态=dict(顶起=1.))]
            ops=[dict(操作="细分",定位=220,半径=4.5,平滑=.55)]
        return doc, "软垫", ops, [pen], control
    if kind == "改线":
        return strip(), "斜片", [dict(操作="优化", 全部=True)], None, None
    check(kind in ("细分", "环切", "平滑"), "拓扑示例请选 细分、环切、改线、平滑、迁移、多级 或 段中")
    if kind == "环切":
        op = dict(操作="环切", 边=[84, 85])
    else:
        op = dict(操作="细分", 定位=84, 半径=3.4, 保护=[84])
        if kind == "平滑":
            op.update(平滑=0.72)
        else:
            op.update(保面=True, 角下限=23)
    return grid(), "弧片", [op], None, None


def torus(u, v):
    s, t = np.meshgrid(np.arange(u) * 2 * np.pi / u, np.arange(v) * 2 * np.pi / v)
    p = np.stack(((6 + 2 * np.cos(t)) * np.cos(s), (6 + 2 * np.cos(t)) * np.sin(s), 2 * np.sin(t)), axis=2)
    faces, uv = [], []
    for j in range(v):
        for i in range(u):
            corners = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            faces.append([(y % v) * u + x % u for x, y in corners])
            uv.extend([[x / u, y / v] for x, y in corners])
    return dict(
        部件=[dict(名称="双环试片", 光滑=True, 形体=dict(函数面=direct(p.reshape(-1, 3), faces, uv=uv)))]
    )


def varied(run):
    """Change orientation, sampling and topology while keeping the physical unit fixed."""
    from morpheion_agentkit.function_mesh import unpack
    from precision_accept import disk
    from pose_accept import example as boxes
    from morpheion_agentkit.pose import stamp

    scans = []
    for n in (13, 21, 37):
        for angle, shear in [(0, 0), (34, 0.35), (71, -0.18), (119, 0.1)]:
            doc = grid(n, n, shear)
            shape = doc["部件"][0]["形体"]
            _, p, tab, uv = unpack(shape["函数面"], corners=True)
            a = np.radians(angle)
            rot = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
            shape["函数面"] = direct(p @ rot.T, [f[1:].tolist() for f in tab], uv=uv)
            scans.append((doc, [dict(操作="细分", 定位=n * n // 2, 半径=4, 保面=True)], 1, 1))
    for u, v in ((18, 12), (36, 24)):
        scans.append((torus(u, v), [dict(操作="细分", 定位=0, 半径=3.6, 保面=True)], 0, 0))
        scans.append((torus(u, v), [dict(操作="环切", 边=[0, 1], 保面=True)], 0, 0))
    scans.append((disk(), [dict(操作="细分", 定位=0, 半径=4.3, 保面=True)], 1, 1))
    errors = []
    for doc, ops, chi, holes in scans:
        out = run([canonical(doc), canonical(ops), "--回装"])
        check(
            all(out[s]["欧拉数"] == chi and out[s]["开口数"] == holes for s in ("原网", "新网")),
            "拓扑量变化",
        )
        r = out["实际求值"]
        check(r["保留点峰差mm"] == 0 and r["双向峰差mm"] < 1e-4, "保面偏差")
        errors.append(r["双向峰差mm"])
    doc, program = boxes()
    program["来源"] = stamp(doc)
    op = [dict(操作="细分", 全部=True, 保面=True)]
    out = run([canonical(doc), canonical(op), "--部件", "乙", "--控制", canonical(program), "--扫段", "4"])
    r = out["实际求值"]
    check(r["复测档数"] == 9 and r["双向峰差mm"] < 1e-4, "转轴件迁移失败")
    return dict(保面组数=len(scans), 双向峰差mm=max(errors), 转轴档数=9, 转轴映射峰差mm=r["映射峰差mm"])


def verify(quiet=True, wide=False):
    from topology_cli import command
    from series_cli import command as stroke
    from pose_accept import paired_example
    from addon_reference import verified
    from session_client import study
    from morpheion_agentkit.pose import plan

    verified()
    panel, meta = study(grid(), "安装包布线", quiet)
    check(panel["顶点组一致"] and panel["过期拦截"] and panel["原件未变"], "安装包复验失败")

    def run(args, rc=0):
        out, code = command(args, True, quiet)
        check(
            code == rc and (rc == 0 or "配方" not in out),
            f"拓扑退出码不符 {code} / {rc} " + str(out.get("未过")),
        )
        if "进程" in out:
            check(out["进程"] == meta["进程"] and not out["已开档"] and out["回位"], "座舱进程改变")
        return out

    data = {k: run(["--示例", k, "--回装"]) for k in ("改线", "环切", "细分", "平滑")}
    flip = data["改线"]["步骤"][0]["区内最小角度"]
    check(flip[1] > flip[0] and data["改线"]["迁移"]["旧点峰移mm"] == 0, "自动改线未改善")
    check(panel["副本点数"] == data["细分"]["新网"]["点"], "侧栏与命令行细分不同")
    for obj in data.values():
        check(
            obj["原网"]["欧拉数"] == obj["新网"]["欧拉数"] == 1
            and not obj["实际求值"]["保留点峰差mm"]
            and not obj["未过"],
            "开口试片改变",
        )
    dense = run(["--示例", "迁移", "--扫段", "4"])
    real = dense["实际求值"]
    check(real["复测档数"] == 9 and real["双向峰差mm"] < 0.00001 and not real["保留点峰差mm"], "动作复验偏差")
    check(dense["迁移"]["补形项"] == 1 and dense["迁移"]["新点带笔数"] > 0, "笔或补形未跟随")
    key = dense["拓扑码"]
    before = run(["--撤回", key])
    again = run(["--重放", key])
    check(
        before["配方"] == dense["起点"] and again["配方"] == dense["配方"] and again["控制"] == dense["控制"],
        "重放与撤回不一致",
    )
    read = lambda k: json.loads(Path(dense[k]).read_text())
    plan(read("配方"), read("控制"))
    doc, control, pen = paired_example(0.35)
    blocked = run(
        [
            canonical(doc),
            canonical([dict(操作="细分", 定位=220, 半径=4.5, 保面=True)]),
            "--笔",
            canonical([pen]),
            "--控制",
            canonical(control),
        ],
        2,
    )
    check(any(x.get("交叉") for x in blocked["未过"]), "未拦截动作穿插")
    over = run(["--示例", "平滑", "--形差上限", "0.00001"], 2)
    check(over["未过"], "未拦截超限形差")
    norm = run(["--示例", "细分", "--法向上限", "0.001"], 2)
    check(norm["未过"] and norm["实际求值"]["法向峰点来源"], "未拦截超限法向")
    edited, code = stroke(
        [
            dense["配方"],
            canonical([dict(半径=4, 控点=[dict(定位=220, 法向=0.001)])]),
            "--部件",
            "软垫",
            "--回装",
        ],
        False,
        quiet,
    )
    check(not code and edited["进程"] == meta["进程"], "带控制的密网试笔失败")
    reduced = run(["--回传", key, edited["配方"], "--扫段", "4"])
    check(reduced["实际求值"]["复测档数"] == 9 and reduced["回传"]["重投影峰差mm"] < 0.001, "带控回传失败")
    check(reduced["实际求值"]["形差上限mm"] == 0.001, "回传遗漏保面形差检查")
    plan(*[json.loads(Path(reduced[k]).read_bytes()) for k in ("配方", "控制")])
    # A relaxed displacement budget should not silently relax a surface tolerance.
    high = data["细分"]
    op = dict(半径=4, 控点=[dict(定位=170, 法向=0.04)])
    fine, code = stroke([high["配方"], canonical([op]), "--回装"], False, quiet)
    check(not code and fine["进程"] == meta["进程"], "保面密网试笔失败")
    rejected = run(["--回传", high["拓扑码"], fine["配方"], "--限差", "0.08"], 2)
    check(
        any("形差上限" in issue["原因"] for issue in rejected["未过"]),
        "放宽重投影限差后仍需检查保面形差",
    )
    backs = []
    for height, rc in [(0.005, 0), (0.12, 2)]:
        op = dict(半径=4, 控点=[dict(定位=84, 法向=height)])
        fine, code = stroke([data["平滑"]["配方"], canonical([op]), "--回装"], False, quiet)
        check(not code and fine["进程"] == meta["进程"], "密网试笔失败")
        r = run(["--回传", data["平滑"]["拓扑码"], fine["配方"]], rc)
        backs.append(r["回传"]["重投影峰差mm"])
    check(backs[0] < 0.001 < backs[1], "回传重投影误差未正确分级")
    report = dict(
        进程=meta["进程"],
        已开档=meta["已开档"],
        安装包=panel,
        改线最小角度=flip,
        试片点数=data["细分"]["前后点数"],
        保面峰差mm=data["细分"]["实际求值"]["双向峰差mm"],
        迁移动作档数=real["复测档数"],
        映射峰差mm=real["映射峰差mm"],
        保留点峰差mm=real["保留点峰差mm"],
        重放一致=True,
        撤回一致=True,
        拒绝穿插=True,
        拒绝形差超限=True,
        回传形差拦截mm=rejected["实际求值"]["双向峰差mm"],
        拒绝法向超限=True,
        带控回传档数=reduced["实际求值"]["复测档数"],
        带控回传峰差mm=reduced["回传"]["重投影峰差mm"],
        回传峰差mm=backs,
    )
    if wide:
        report["交叉复验"] = varied(run)
    return report
