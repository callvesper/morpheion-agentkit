"""Exercise the installed CLI path with profile controls and a mid-path collision."""

from morpheion_core.core import check
from morpheion_core.routes import canonical
from pose_accept import paired_args
from pose_cli import command as motion
from series_cli import example, run
from morpheion_core import json_io as json


def profiles():
    center = 840
    return [
        dict(
            半径=8,
            塑形=dict(
                方式="曲线", 点号=[center + i for i in (-9, -6, -3)], 推量=[0.04, 0.1, 0.04], 方向=[0, 0, 1]
            ),
            扫量上限mm3=20,
        ),
        dict(
            半径=9,
            保持前笔=True,
            塑形=dict(
                方式="截面",
                点号=[center + i for i in (-123, 3, 123, -2)],
                中心=[0, 0, 0],
                方向=[0, 0, 1],
                比例=0.99,
            ),
        ),
        dict(
            半径=8,
            保持前笔=True,
            塑形=dict(
                方式="定向", 点号=[center + i for i in (4, 8)], 中心=[0, 0, 0], 方向=[1, 0, 0], 比例=0.992
            ),
        ),
        "撤回",
        "恢复",
    ]


def verify(quiet=True):
    raw, _ = example()
    result, code = run(raw, profiles(), live=True, verbose=True, quiet=quiet)
    check(
        not code and result["留笔"] == 3 and not result["静区峰移mm"] and result["重放一致"], "连雕回装失败"
    )
    replay, rc = run(raw, result["重放笔"], quiet=quiet)
    check(not rc and result["配方"] == replay["配方"], "复写笔迹与回装配方不同")
    angles = []
    for turn in (0, 33):
        curved, stroke = saddle(61, turn)
        trial, rc = run(curved, [stroke], live=True, verbose=True, quiet=quiet)
        check(not rc and trial["静区峰移mm"] == 0 and trial["进程"] == result["进程"], "收束回装失败")
        angles.append(trial["逐笔"][0]["折角差度"])
    check(max(angles) < 3 and abs(angles[0] - angles[1]) < 0.005, "收束旋转偏差")
    args = paired_args()
    args[3] = canonical([json.loads(args[3]), dict(半径=5, 控点=[dict(定位=214, 法向=0.03)], 保持前笔=True)])
    pair, rc = motion(args + ["--扫段", "4"], True, quiet)
    check(
        not rc and pair["复测档数"] == 9 and len(pair["重放笔"]) == 2 and pair["回位"] and not pair["未过"],
        "多笔动作失败",
    )
    scan = pair["扫段"]
    check(
        pair["选区"][0]["类型"] == "动作峰边" and pair["选区"][0]["点号"] == scan["折角差度"]["峰边点号"],
        "峰边定位错误",
    )
    check(
        scan["折角差度"]["读数"] == pair["最高折角差度"] and len(scan["折角差度"]["峰边点号"]) == 2,
        "折角峰边缺失",
    )
    check(result["进程"] == pair["进程"] and not pair["已开档"], "连雕与动作进程不一致")
    # Both endpoints are clear. Only the middle sample intersects.
    from pose_accept import block
    from morpheion_core.pose import sparse, stamp
    import numpy as np

    fixed = block("固定", [0.0, 0.0, 0.0])
    moving = block("移动", [5.0, 0.4, 0.1])
    points = np.asarray(moving.points)
    scene = dict(部件=[fixed.recipe()[0], moving.recipe()[0]])
    program = dict(
        来源=stamp(scene),
        主件="固定",
        转轴={},
        形态={"横穿": {"移动": sparse(points, points - [10.0, 0.0, 0.0])}},
        复测=[dict(名称="终点", 形态=dict(横穿=1.0))],
    )
    args = [canonical(scene), canonical(program)]
    ends, rc = motion(args + ["--定位"], False, quiet)
    check(not rc and not ends["未过"], "两端原本应当分离")
    mid, rc = motion(args + ["--扫段", "4"], False, quiet)
    check(rc == 2 and mid["扫段"]["穿插档"] == ["段1·2/4"] and mid["进程"] == pair["进程"], "中间穿插漏报")
    return dict(
        进程=pair["进程"],
        收束折角=angles,
        拦截中间穿插=True,
        已开档=0,
        留笔=3,
        静区峰移mm=0,
        重放一致=True,
        累计峰移mm=result["累计峰移mm"],
        扫段=scan,
    )


def saddle(n, angle, skew=0.3):
    from adaptive_accept import specimen

    item, _ = specimen(n, angle, skew, 0.8, False)

    def point(x, y):
        half = n // 2
        return (half + round(half * y / 20)) * n + half + round(half * x / 20)

    stroke = dict(
        半径=13,
        收束=True,
        控点=[dict(定位=point(i, j), 位移=[0.0, 0.0, 0.5]) for i in (-4, 4) for j in (-4, 4)],
        保护=[point(-9, -2), point(0, 11)],
    )
    return dict(部件=[item]), stroke
