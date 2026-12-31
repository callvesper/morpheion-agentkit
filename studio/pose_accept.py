"""Live control, occlusion and rejection tests on two anonymous closed components."""

import hashlib
from morpheion_core import json_io as json
from pathlib import Path
import numpy as np
from morpheion_core.cage import Cage
from morpheion_core.core import check
from morpheion_core.pose import stamp, sparse, plan, projected
from morpheion_core.function_mesh import unpack
from morpheion_core.routes import canonical


def block(name, offset):
    c = Cage(name)
    p = np.array([(x, y, z) for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)]) + offset
    c.add(p)
    for i, row in enumerate(
        [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [1, 3, 7, 5], [2, 3, 7, 6], [0, 2, 6, 4]]
    ):
        if i in (0, 2):
            c.label(("端面" if not i else "壁面"))
        c.face(row)
    return c


def example():
    a, b = block("甲", [0.0, 0.0, 0.0]), block("乙", [5.0, 0.0, 0.0])
    p, q = np.asarray(a.points), np.asarray(b.points)
    source = dict(部件=[a.recipe()[0], b.recipe()[0]])
    program = dict(
        来源=stamp(source),
        主件="甲",
        转轴={"乙": [5.0, 0.0, 0.0]},
        形态={"伸展": {"甲": sparse(p, p * [1.4, 1, 1]), "乙": sparse(q, q * [1, 1.1, 1])}},
        复测=[
            dict(名称="半开", 形态={"伸展": 0.5}),
            dict(名称="组合", 形态={"伸展": 0.7}, 旋转度={"乙": [3, 4, 5]}),
        ],
    )
    return source, program


def run(verbose=False, quiet=False):
    from pose_cli import command
    from sight_cli import command as view
    from morpheion_core.blend_curves import fit

    source, program = example()
    program["作用域"] = {"伸展": {k: {"面组": ["端面", "壁面"]} for k in ("甲", "乙")}}
    program["局部原点"] = {"甲": [0.0, 0.0, 1.0]}
    base = unpack(source["部件"][0]["形体"]["函数面"])[1]

    def target(a, b):
        return base * [1.0 + 0.4 * a, 1.0, 1.0] + [0.0, a * b * (a - 0.3 * b) ** 2, 0.5 * b + a * (1 - a)]

    program["形态"]["抬升"] = {"甲": sparse(base, target(0.0, 1.0))}
    program["作用域"]["抬升"] = {"甲": {"面组": ["端面", "壁面"]}}
    program["复测"][-1]["形态"]["抬升"] = 0.43
    program["弧线补形"] = [fit("甲", ["伸展", "抬升"], base, program["形态"], target)]
    raw = canonical(source)
    params = [raw, canonical(program), "--样件", "--静帧", "组合"]
    report, rc = command(params, True, quiet)
    check(rc == 0 and report["回位"] and not report["未过"] and report["回读一致"], "控制求值或回读异常")
    check(report["分档"] == report["回读"] and len(report["回读"]) == 3, "复验档位不全")
    check(report["静区峰移mm"] == 0 and not report["未指定作用域"], "动作静区或作用域不符")
    leak = dict(program, 作用域={"伸展": {"甲": {"面组": ["端面"]}, "乙": {"面组": ["端面", "壁面"]}}})
    try:
        command([raw, canonical(leak), "--样件"], False, quiet)
    except ValueError as err:
        check("越出" in str(err) and "误动 8 点" in str(err), "误动拦截原因不符")
    else:
        raise ValueError("共边误动未拦截")
    check(all(v == 8 for k in report["分档"][1:] for v in k["移动点"].values()), "控制未联动")
    info = json.loads(Path(report["记录"]).read_text())
    path = Path(report["样件"])
    check(hashlib.sha256(path.read_bytes()).hexdigest() == info["sha256"], "样件摘要变化")
    reuse, rc = command(params, False, quiet)
    check(not rc and reuse["复用"] and reuse["回读一致"] and reuse["样件"] == str(path), "重复读回失败")
    centers, edits, cases = plan(source, program)
    coords = {i["名称"]: unpack(i["形体"]["函数面"])[1] for i in source["部件"]}
    dst = projected(coords, centers, edits, *cases[-1][1:])
    check(report["补形项"] > 0 and abs(dst["甲"] - target(0.7, 0.43)).max() < 1e-6, "补形偏离独立参照")
    snap = json.loads(Path(report["静帧"]["组合"]).read_text())
    for item in snap["部件"]:
        _, p, f = unpack(item["形体"]["函数面"])
        check(
            (f[:, 0] == 3).all() and np.linalg.norm(p - dst[item["名称"]], axis=1).max() < 1e-5,
            "烘焙位置或面分割改变",
        )
        check(item["面组"] == [[0, 4, "端面", "灰模"], [4, 12, "壁面", "灰模"]], "烘焙面组映射错误")
    q = coords["乙"]
    bad = dict(
        program,
        作用域={},
        弧线补形=[],
        形态={"相撞": {"乙": sparse(q, q - [4.2, 0.33, 0.11])}},
        复测=[dict(名称="冲突", 形态={"相撞": 1.0})],
    )
    rejected, rc = command([raw, canonical(bad), "--样件", "--静帧", "冲突"], True, quiet)
    check(
        rc == 2 and rejected["未过"][0]["交叉"] and "样件" not in rejected and "静帧" not in rejected,
        "穿插应拒绝导出",
    )
    windows = [dict(名称="观测", 部件="乙", 角度=[0, 0], 范围mm=[-2, -2, 7, 2], 格数=[180, 80])]
    behind = dict(部件=[source["部件"][0], block("乙", [0, 4, 0]).recipe()[0]])
    vis, rc = view([raw, "--标尺", canonical(windows), "--对照", canonical(behind)], True, quiet)
    a, b = vis["现状"]["观测"], vis["对照"]["观测"]
    check(
        not rc and a["状态"] == "可见" and a["可见面积mm2"] == 4 and a["左轮廓至目标mm"] == [5.0, 5.0, 5.0],
        "视窗尺寸错误",
    )
    check(b["状态"] == "遮挡" and b["遮挡"] == b["目标命中"] == 1600 and b["可见"] == 0, "遮挡误判为缺测")
    win = dict(windows[0], 范围mm=[40, 0, 50, 10])
    missed, rc = view([raw, "--标尺", canonical([win])], True, quiet)
    check(rc == 2 and missed["现状"]["观测"]["状态"] == "目标缺测", "缺测误判")
    for row in (report, reuse, rejected, vis, missed):
        check(row["进程"] == report["进程"] and row["已开档"] == 0 and row["回位"], "进程切换或场景污染")
    from addon_reference import verified
    from session_client import study

    verified()
    panel, meta = study(dict(基准=source, 控制=program), "安装包动作", quiet)
    check(panel["回位"] and meta["进程"] == report["进程"], "动作面板后台发生变化")
    pairs, leaks = verify_pairs(quiet)
    check(pairs["进程"] == report["进程"], "动作对照切换进程")
    out = dict(
        试笔对照=pairs["复测档数"],
        试笔误带点=leaks["误带"][0]["点号"],
        原动作定位一致=True,
        试笔随轴旋转=True,
        拒绝带笔穿插=True,
        拒绝视窗缺测=True,
        插件=panel,
        进程=report["进程"],
        已开档=0,
        回位=True,
        档数=3,
        控制联动=True,
        求值峰差mm=report["最大求值差mm"],
        静帧面组一致=True,
        回读一致=True,
        复用回读=True,
        拒绝穿插=True,
        拒绝误带=True,
        补形项=report["补形项"],
        静区峰移mm=report["静区峰移mm"],
        样件编号=report["样件编号"],
        视窗=["可见", "遮挡", "目标缺测"],
    )
    if verbose:
        out.update(分档=report["分档"], 反例=rejected["未过"], 窗口=vis, 样件=str(path))
    return out


def paired_example(clearance=2.0, leak=False):
    """Closed pad, two independent deformations and a near contact."""
    c = Cage("软垫")
    n = 21
    c.add([[x - 10, y - 10, 0.0] for y in range(n) for x in range(n)])
    c.label("上面")
    for i in range(n - 1):
        for j in range(n - 1):
            u = i * n + j
            c.face([u, u + 1, u + n + 1, u + n])
    rim = [
        *range(n - 1),
        *range(n - 1, n * n - n, n),
        *range(n * n - 1, n * n - n, -1),
        *range(n * n - n, 0, -n),
    ]
    c.label("周边")
    center = len(c.points)
    c.add([[0.0, 0.0, -5.0]])
    for i, u in enumerate(rim):
        c.face([rim[(i + 1) % len(rim)], u, center])
    p = np.array(c.points)
    a = np.zeros_like(p)
    gain = np.maximum(0, 1 - (p[: n * n, :2] ** 2).sum(1) / 64) ** 3
    a[: n * n, 2] = 0.25 * gain
    b = np.zeros_like(p)
    b[: n * n, 0] = gain * 0.25
    if leak:
        a[0, 2] = 0.01
    other = block("触块", [0.1, 0.2, 1.0 + clearance])
    source = dict(部件=[c.recipe()[0], other.recipe()[0]])
    pen = dict(半径=8, 控点=[dict(定位=220, 位移=[0.0, 0.0, 0.2])], 保护=[225])
    shape = {"顶起": {"软垫": sparse(p, p + a)}, "横移": {"软垫": sparse(p, p + b)}}
    program = dict(
        主件="软垫",
        来源=stamp(source),
        转轴={},
        形态=shape,
        作用域={k: {"软垫": {"面组": ["上面"]}} for k in shape},
        复测=[dict(名称="中间", 形态=dict(顶起=0.5, 横移=0.5)), dict(名称="全开", 形态=dict(顶起=1.0))],
    )
    return source, program, pen


def paired_args(clearance=2.0, leak=False, *, missing=False):
    doc, program, pen = paired_example(clearance, leak)
    rulers = [dict(名称="中心", 长=[220, 225], 宽=[220, 220 + 42])]
    window = dict(名称="触块", 部件="触块", 角度=[0, 0], 范围mm=[-2, -1, 2, 5], 格数=[80, 120])
    if missing:
        window["范围mm"] = [20, 0, 24, 6]
    return [
        canonical(doc),
        canonical(program),
        "--试笔",
        canonical(pen),
        "--量尺",
        canonical(rulers),
        "--视窗",
        canonical([window]),
    ]


def verify_pairs(quiet):
    from pose_cli import command

    def compare(**kwargs):
        result, rc = command(paired_args(**kwargs), True, quiet)
        check(
            result["回位"] and result["已开档"] == 0 and not {"样件", "静帧"}.intersection(result),
            "试笔写出或未回位",
        )
        return result, rc

    good, rc = compare()
    check(not rc and good["复测档数"] == 3 and good["重叠档数"] == 2 and not good["未覆盖"], "同档带笔未过")
    check(
        good["保护峰移mm"] == good["笔外峰移mm"] == good["静区峰移mm"] == 0
        and good["最大控点误差mm"] < 0.00001
        and not good["误带"],
        "试笔定位异常",
    )
    middle = good["分档"][1]["试笔"]
    check(
        middle["量尺"]["中心"]["长宽差mm"][0] != 0
        and good["最大长宽变化mm"]["中心"][0] >= abs(middle["量尺"]["中心"]["长宽差mm"][0])
        and good["最大可见宽高变化mm"]["触块"] == middle["视窗"]["触块"]["可见宽高差mm"] == [0.0, 0.0],
        "量尺或视窗未区分同档前后",
    )
    leak, rc = compare(leak=True)
    check(rc == 2 and leak["误带"][0]["点号"] == [0], "未找到越界动作")
    fault = paired_args(leak=True)
    plain, rc = command(fault[:2] + ["--定位"], False, quiet)
    check(
        rc == 2
        and plain["选区"] == leak["选区"]
        and plain["误带"] == leak["误带"]
        and "分档" not in plain
        and "样件" not in plain
        and "静帧" not in plain,
        "无笔时的误带定位和带笔对照不一致",
    )
    brief, rc = command(fault + ["--定位"], False, quiet)
    check(rc == 2 and brief["选区"] == plain["选区"] and "分档" not in brief, "试笔定位简报丢失点号")
    clean, rc = command(paired_args()[:2] + ["--定位"], True, quiet)
    check(not rc and not clean["选区"] and not clean["未过"] and len(clean["分档"]) == 3, "无笔定位误报")
    check(
        all(r["回位"] and r["进程"] == good["进程"] and not r["已开档"] for r in (plain, brief, clean)),
        "定位时切换进程或未回位",
    )
    hit, rc = compare(clearance=0.35)
    check(
        rc == 2
        and hit["分档"][-1]["试笔"]["交叉"]
        and all(not row["交叉"] for row in hit["分档"])
        and not hit["分档"][0]["试笔"]["交叉"],
        "未区分带笔动作与原动作穿插",
    )
    missing, rc = compare(missing=True)
    check(
        rc == 2
        and missing["分档"][0]["试笔"]["视窗"]["触块"]["可见宽高差mm"] is None
        and missing["最大可见宽高变化mm"]["触块"] is None,
        "缺测误报零变化",
    )
    turning = paired_args()
    program = json.loads(turning[1])
    program["转轴"] = {"软垫": [0, 0, -1]}
    program["复测"].append(dict(名称="转动", 形态=dict(顶起=0.7, 横移=0.3), 旋转度={"软垫": [3, 5, 11]}))
    turning[1] = canonical(program)
    rotated, rc = command(turning, True, quiet)
    case = rotated["分档"][-1]["试笔"]
    check(
        not rc
        and rotated["回位"]
        and not rotated["已开档"]
        and case["无笔静区"]["实测点"] == case["有笔静区"]["实测点"] == 0
        and case["笔迹残差"]["峰移mm"] < 0.00001
        and case["控点误差mm"] < 0.00001,
        "整件旋转时笔迹未随转轴或误判了静区",
    )
    check(len({r["进程"] for r in (good, leak, hit, missing, rotated)}) == 1, "试笔后台切换")
    return good, leak
