"""Group, mount or animate a provided set of ornaments in millimetres."""

import math

from morpheion_agentkit.core import check
from morpheion_agentkit.orn_motion import animate
from morpheion_agentkit.orn_mount import arrange
from morpheion_agentkit.orn_path import along
from morpheion_agentkit.orn_route import route
from morpheion_agentkit.orn_stack import stack
from morpheion_agentkit.ornament import Assembly
from loft_payload import publish
from station import read_recipe

USAGE = "饰组 recipe.json [--动态 motion.json] [--工程]，或 饰组 --示例 [--排列 | --动态 | --悬浮 | --通道 | --沿线 | --分层 | --弧面 | --环排 | --随面 | --随片 | --柔链 | --摆避 | --随骨摆] [--工程]。也可用 饰组 recipe.json --随骨摆 --工程"


def example():
    p = [
        dict(
            名="底环",
            形="环",
            层="固定",
            材质="铜",
            中心=[0.0, 0.0, 0.0],
            横轴=[12.0, 0.0, 0.0],
            纵轴=[0.0, 0.0, 12.0],
            管半径=1.65,
            周分=40,
        ),
        dict(
            名="轴珠",
            形="珠",
            层="固定",
            材质="珀",
            中心=[0.0, 0.0, 0.0],
            横轴=[6.0, 0.0, 0.0],
            纵轴=[0.0, 0.0, 6.0],
            半厚=6.0,
        ),
    ]
    for k, sign in (("东", 1.0), ("西", -1.0)):
        x = sign
        for j in range(3):
            p.append(
                dict(
                    名=k + "翎" + str(j + 1),
                    形="翼片",
                    层=k,
                    材质="青瓷" if j % 2 == 0 else "冰",
                    路径=[
                        [7.0 * x, 0.0, 5.0 - 2.0 * j, 1.0, 1.3, 0.55, 0.0],
                        [24.0 * x, 1.0 - 1.5 * j, 19.0 - 6.0 * j, 4.0, 5.0, 1.2, 2.0 * x],
                        [46.0 * x, 2.0 - 3.0 * j, 30.0 - 10.0 * j, 6.0, 7.0, 0.9, 8.0 * x],
                        [(70.0 - 4.0 * j) * x, 0.0 - 1.5 * j, 38.0 - 13.0 * j, 0.2, 0.25, 0.08, 12.0 * x],
                    ],
                    正向=[0.0, -1.0, 0.0],
                    保护点=1,
                    中脊=0.75,
                    翘边=0.10,
                    分段=6,
                )
            )
    p.extend(
        [
            dict(
                名="挑杆",
                形="圆线",
                层="外端",
                材质="铜",
                路径=[[69.0, 0.0, 37.0, 1.2], [83.0, 0.0, 43.0, 0.9], [94.0, 0.0, 39.0, 0.7]],
                保护点=1,
            ),
            dict(
                名="悬线",
                形="圆线",
                层="坠",
                材质="铜",
                路径=[[94.0, 0.0, 39.0, 0.42], [94.0, 0.0, 7.0, 0.4]],
                保护点=1,
            ),
            dict(
                名="坠晶",
                形="晶石",
                层="坠",
                材质="晶",
                中心=[94.0, 0.0, 0.0],
                横轴=[4.5, 0.0, 0.0],
                纵轴=[0.0, 0.0, 8.0],
                半厚=3.0,
                水滴=0.5,
                尖角=0.35,
            ),
        ]
    )
    p.append(
        dict(
            名="横梁",
            形="圆线",
            路径=[[-12.0, 0.0, 0.0, 0.85], [12.0, 0.0, 0.0, 0.85]],
            层="固定",
            材质="铜",
        )
    )
    links = [
        ["底环", "横梁", 0.0],
        ["轴珠", "横梁", 0.0],
        ["东翎1", "挑杆", 0.0],
        ["挑杆", "悬线", 0.0],
        ["悬线", "坠晶", 0.0],
    ]
    for key, sign in (("东", 1.0), ("西", -1.0)):
        p.append(
            dict(
                名=key + "座",
                形="珠",
                层="固定",
                材质="铜",
                中心=[sign * 7.0, 0.0, 3.0],
                横轴=[3.8, 0.0, 0.0],
                纵轴=[0.0, 0.0, 3.8],
            )
        )
        links.append([key + "座", "横梁", 0.0])
        links.extend([[key + "座", key + "翎" + str(i + 1), 0.0] for i in range(3)])
    model = dict(组名="双扇试架", 零件=p)
    joints = [
        dict(名称=k, 带动层=[k], 转轴=[0.0, 0.0, 1.0], 支点=[7.0 if k == "东" else -7.0, 0.0, 3.0])
        for k in ("东", "西")
    ]
    joints.extend(
        [
            dict(名称="折", 上级="东", 带动层=["外端"], 转轴=[0.0, 1.0, 0.0], 支点=[69.0, 0.0, 37.0]),
            dict(
                名称="悬",
                上级="折",
                带动层=["坠"],
                支点=[94.0, 0.0, 39.0],
                摆长mm=39.0,
                限摆度=33.0,
                保速=0.74,
            ),
        ]
    )
    poses = []
    for j in range(49):
        a = math.pi * min(j, 36) / 18.0
        w = 0.5 - 0.5 * math.cos(a)
        poses.append(dict(东=35.0 * w, 西=-35.0 * w, 折=15.0 * w))
    return model, dict(
        关节=joints,
        帧=poses,
        连接=links,
        隔离=[["东", "西"], ["坠", "固定"], ["坠", "西"]],
        收尾帧=9,
        帧率=24,
    )


def placements():
    p = [[x, y, 0.013 * x * x] for x in (-28.0, 0.0, 28.0) for y in (-12.0, 12.0)]
    t = [[0, 2, 1], [1, 2, 3], [2, 4, 3], [3, 4, 5]]
    template = dict(
        组名="弧面珠座",
        零件=[
            dict(名="圈", 形="环", 中心=[0, 0, 0.8], 横轴=[6.0, 0, 0], 纵轴=[0, 6.0, 0], 管半径=0.7),
            dict(
                名="嵌", 形="晶石", 中心=[0, 0, 2.0], 横轴=[4.0, 0, 0], 纵轴=[0, 4.0, 0], 半厚=1.9, 环分=8
            ),
        ],
    )
    loc = [
        dict(编号=str(i + 1), 面=i, 重心=[0.34, 0.33, 0.33], 转角度=i * 15.0, 比例=0.82 + i * 0.04)
        for i in range(len(t))
    ]
    return dict(模板=template, 承载面=dict(点=p, 三角=t), 挂点=loc)


def chain():
    return dict(
        组名="弧线珠链",
        线形="珠链",
        引导=[
            [-48.0, 0.0, 0.0],
            [-25.0, -6.0, -19.0],
            [0.0, -9.0, -25.0],
            [25.0, -6.0, -19.0],
            [48.0, 0.0, 0.0],
        ],
        半宽mm=0.42,
        珠半径mm=1.68,
        珠间距mm=6.0,
        分段=8,
    )


def channel():
    return dict(
        组名="双姿通道",
        原点=[-36.0, -21.0, -12.0],
        格距mm=3.0,
        格数=[25, 15, 9],
        搜索半径mm=14.0,
        起格=[0, 7, 4],
        终格=[24, 7, 4],
        半径mm=1.4,
        余量mm=2.0,
        期望净空mm=7.0,
        球组=[
            [[-7.0, 2.0, 0.0, 9.0], [11.0, 5.0, 0.0, 8.0]],
            [[-5.0, -3.0, 0.0, 8.0], [9.0, -1.0, 0.0, 7.0]],
        ],
    )


def floating():
    core = dict(
        名="内座",
        形="珠",
        中心=[0.0, 0.0, 0.0],
        横轴=[10.0, 0.0, 0.0],
        纵轴=[0.0, 0.0, 14.0],
        半厚=7.0,
        层="芯",
        材质="玉",
    )
    base = dict(
        名="嵌槽",
        形="环",
        中心=[0.0, 0.0, 0.0],
        横轴=[12.0, 0.0, 0.0],
        纵轴=[0.0, 0.0, 16.0],
        管半径=2.2,
        层="芯",
        材质="金",
    )
    tip = dict(
        名="悬晶",
        形="晶石",
        中心=[0.0, 0.0, 27.0],
        横轴=[5.0, 0.0, 0.0],
        纵轴=[0.0, 0.0, 6.0],
        半厚=2.8,
        层="浮",
        材质="晶",
        环分=8,
        尖角=0.6,
    )
    leaf = dict(
        名="浮翎",
        形="翼片",
        层="浮",
        材质="羽",
        路径=[
            [0.0, 1.0, 29.0, 1.8, 1.2, 0.8, 0.0],
            [6.0, 1.0, 36.0, 2.8, 4.2, 1.1, 3.0],
            [21.0, 2.0, 39.0, 3.8, 4.5, 1.0, 6.0],
            [32.0, 2.0, 46.0, 0.12, 0.12, 0.08, 8.0],
        ],
        正向=[0.0, -1.0, 0.0],
        分段=6,
        保护点=1,
    )
    joints = [
        dict(名称="摆轴", 带动层=["芯"], 转轴=[0.0, 1.0, 0.0], 支点=[0.0, 0.0, 0.0]),
        dict(
            名称="浮座",
            上级="摆轴",
            带动层=["浮"],
            悬浮基点=[0.0, 0.0, 0.0],
            支点=[0.0, 0.0, 27.0],
            随位置=0.74,
            随朝向=0.23,
        ),
    ]
    frames = [dict(摆轴=32.0 * math.sin(i * math.pi / 20.0)) for i in range(41)]
    return dict(组名="悬浮试架", 零件=[core, base, tip, leaf]), dict(
        关节=joints,
        帧=frames,
        隔离=[["芯", "浮"]],
        连接=[["嵌槽", "内座", 0.0], ["悬晶", "浮翎", 0.0]],
        留空=[["嵌槽", "悬晶", 2.0], ["内座", "悬晶", 5.0], ["嵌槽", "浮翎", 5.0]],
    )


def avoidance():
    """A descending pin sweeps across the rod's rest line. Let the pendant turn out of its way."""
    import numpy as np

    p = [0.0, 0.0, 34.0]
    raw = dict(
        组名="让摆试架",
        零件=[
            dict(
                名="顶座",
                层="架",
                形="环",
                中心=p,
                横轴=[0.0, 3.7, 0.0],
                纵轴=[0.0, 0.0, 3.7],
                管半径=0.83,
                材质="银",
            ),
            dict(
                名="吊索",
                层="链",
                形="圆线",
                路径=[[0.0, 0.0, 37.5, 0.61], [0.0, 0.0, 0.0, 0.61]],
                材质="银",
            ),
            dict(
                名="落晶",
                层="链",
                形="晶石",
                中心=[0.0, 0.0, 0.0],
                横轴=[2.75, 0.0, 0.0],
                纵轴=[0.0, 0.0, 5.5],
                半厚=1.95,
                尖角=0.74,
                材质="晶",
            ),
            dict(
                名="试球",
                层="挡",
                形="珠",
                中心=[18.0, 0.0, 13.0],
                横轴=[4.0, 0.0, 0.0],
                纵轴=[0.0, 0.0, 4.0],
                半厚=4.0,
                材质="铜",
                环分=16,
            ),
        ],
    )
    tracks = []
    poses = []
    for t in np.arange(49) * np.pi / 24.0:
        center = np.array([18.0 * np.cos(t), 0.0, 13.0 + 1.25 * np.sin(t)])
        poses.append([center.tolist() + [4.1]])
        tracks.append((center + np.array([[-1.0, 0.0, -1.0], [1.0, 0.0, -1.0], [0.0, 0.0, 2.0]])).tolist())
    block = dict(
        包络长mm=40.0,
        半径mm=3.8,
        方向=[0.0, -1.0, 0.0],
        球轨=poses,
        间距mm=0.75,
        预留mm=0.5,
        顺摆系数=4.0,
        最大偏转度=55.0,
        采样数=221,
        单步转角度=9.0,
    )
    return raw, dict(
        关节=[
            dict(名称="垂摆", 支点=p, 带动层=["链"], 摆长mm=34.0, 限摆度=22.0, 避让=block),
            dict(名称="挡球", 带动层=["挡"], 三角轨=tracks, 重心=[1 / 3] * 3, 支点=poses[0][0][:3]),
        ],
        帧=[{} for _ in poses],
        隔离=[["挡", "链"], ["挡", "架"]],
        连接=[["落晶", "吊索", 0.0], ["顶座", "吊索", 0.0]],
    )


def lace():
    """A silver thread spans three rigid bodies. Middle stone follows a moving mount."""
    import numpy as np

    from morpheion_agentkit.orn_lace import lengths

    p = np.array(
        [[-26.0, 0.0, 0.0], [-13.0, 0.0, -6.0], [0.0, 0.0, -9.0], [13.0, 0.0, -6.0], [26.0, 0.0, 0.0]]
    )
    raw = dict(
        组名="三点柔链",
        零件=[
            dict(
                名="柔线",
                层="线",
                形="圆线",
                路径=[[*q.tolist(), 0.55] for q in p],
                保护点=1,
                材质="银",
                分段=8,
                环分=8,
            )
        ],
    )
    bones = []
    names = ["左座", "坠石", "右座"]
    links = []
    for i, k in enumerate(names):
        q = p[i * 2]
        raw["零件"].append(
            dict(
                名=k,
                层=k,
                形="晶石",
                中心=q.tolist(),
                横轴=[2.15, 0.0, 0.0],
                纵轴=[0.0, 0.0, 3.3],
                半厚=1.5,
                尖角=0.72,
                材质="冰" if i == 1 else "银",
            )
        )
        links.append([k, "柔线", 0.0])
        coords = np.array([[-1.0, 0.0, -1.0], [1.0, 0.0, -1.0], [0.0, 0.0, 2.0]]) + q
        track = []
        for tick in np.arange(25) * np.pi / 12.0:
            delta = (np.array([1.25, 2.65, -4.8]) if i == 1 else np.array([i - 1.0, 0.0, 0.0])) * np.sin(
                tick
            )
            track.append((coords + delta).tolist())
        bones.append(dict(名称=k, 带动层=[k], 支点=q.tolist(), 三角轨=track, 重心=[1.0 / 3.0] * 3))
    rec = dict(骨列=names, 分段=lengths(p)[::2].tolist(), 边长比=[0.79, 1.23])
    return raw, dict(
        关节=bones,
        帧=[{} for _ in track],
        柔链={"线": rec},
        连接=links,
        隔离=[["左座", "坠石"], ["坠石", "右座"]],
    )


def patched():
    """One corner ripples on top of a turning plate. Resolve its orientation over adjacent rings."""
    import numpy as np

    from morpheion_agentkit.orn_follow import follow
    from morpheion_agentkit.orn_mount import hinge
    from morpheion_agentkit.orn_patch import neighborhood, payload, plate

    grid = np.arange(64).reshape(8, 8)
    p = np.asarray([[(i - 3.5) * 4.0, (j - 3.5) * 4.0, 0.0] for i in range(8) for j in range(8)])
    f = np.array([27, 35, 36, 28])
    e = np.vstack([np.column_stack((rows[:, :-1].ravel(), rows[:, 1:].ravel())) for rows in (grid, grid.T)])
    ids, w = neighborhood(p, e, f, 14.0)
    seq = []
    for angle in np.arange(25) * np.pi / 12.0:
        q = p.copy()
        q[27, 2] += 1.15 * math.sin(3 * angle)
        m = hinge([0, 0, 0], [1.0, 2.0, 0.1], 34.0 * math.sin(angle))
        seq.append(q[ids] @ m[:3, :3].T + m[:3, 3] + [6.0 * math.sin(angle), 0.0, 0.0])
    data = np.asarray(seq)
    raw, motion = follow(placements()["模板"], plate(data, 4)[:, None], shift=2.2, scale=0.64, turn=14.0)
    motion["关节"][0]["邻域"] = payload(data, w, 4)
    return raw, motion


def wrapping():
    import numpy as np

    from morpheion_agentkit.orn_follow import follow

    fixture = placements()
    p = np.array(fixture["承载面"]["点"])
    t = np.array(fixture["承载面"]["三角"])
    frames = []
    for i in range(25):
        amount = math.sin(i * math.pi / 12.0)
        q = p.copy()
        q[:, 2] += amount * (8.0 + 0.23 * p[:, 0] + 0.07 * p[:, 1])
        q[:, 0] += amount * (6.0 - 0.045 * p[:, 1])
        frames.append(q[t])
    raw, run = follow(fixture["模板"], frames, shift=1.9, scale=0.66, turn=17.0)
    run["隔离"] = [["挂1", "挂2"], ["挂2", "挂3"], ["挂3", "挂4"]]
    return raw, run


def radial():
    spec = dict(
        组名="九瓣盘",
        零件=[
            dict(
                名="瓣",
                形="翼片",
                路径=[
                    [0.0, 0.0, 3.0, 0.5, 0.5, 0.3, 0.0],
                    [0.0, -1.0, 12.0, 3.0, 3.0, 1.0, 4.0],
                    [0.5, 0.0, 21.0, 5.0, 5.0, 0.9, 9.0],
                    [1.0, 4.0, 31.0, 0.1, 0.12, 0.05, 14.0],
                ],
                中脊=0.48,
                翘边=0.12,
                正向=[0.0, -1.0, 0.0],
                材质="釉",
                保护点=1,
            ),
            dict(
                名="珠",
                形="珠",
                中心=[0.0, -1.0, 6.0],
                横轴=[1.35, 0.0, 0.0],
                纵轴=[0.0, 0.0, 1.35],
                材质="珠",
            ),
        ],
    )
    return dict(
        模板=spec, 环排=dict(中心=[0.0, 0.0, 0.0], 转轴=[0.0, 1.0, 0.0], 数量=9, 分层=True, 前缀="环")
    )


def laminate():
    leaf = along(
        dict(
            组名="三重片",
            线形="翼片",
            引导=[[-26.0, 0.0, -5.0], [-11.0, 0.0, 0.0], [15.0, 0.0, 2.0], [29.0, 0.0, 10.0]],
            半宽mm=5.0,
            半厚mm=1.6,
            分段=3,
            翘边=0.06,
        )
    )
    base = leaf["零件"][0]
    parts = []
    for name, offset in (("一", -3.0), ("二", 0.0), ("三", 3.0)):
        part = dict(base, 名=name, 层=name, 材质=name)
        part["路径"] = [[x, y, z + offset, *v] for x, y, z, *v in base["路径"]]
        parts.append(part)
    return dict(
        原组=dict(组名=leaf["组名"], 零件=parts),
        沿向=[0.0, 1.0, 0.0],
        层序=["一", "二", "三"],
        锁定=["二"],
        余量mm=0.8,
        行程mm=12.0,
    )


def bowed():
    raw, _ = stack(laminate())
    data = dict(
        原点=[0.0, 0.0, 0.0],
        横轴=[1.0, 0.0, 0.0],
        纵轴=[0.0, 0.0, 1.0],
        横站=[-45.0, -22.0, 0.0, 20.0, 42.0],
        纵站=[-25.0, 0.0, 25.0],
        原深度=0.0,
        目标深度=[[11.0, 3.0, -2.0, 4.0, 12.0], [13.0, 4.0, 0.0, 5.0, 12.0], [14.0, 6.0, 2.0, 6.0, 15.0]],
        厚比=[[0.8, 0.86, 1.0, 0.86, 0.8], [0.95, 1.0, 1.2, 1.0, 0.95], [0.85, 0.92, 1.0, 0.92, 0.85]],
    )
    for item in raw["零件"]:
        item["弧面"] = data
    motion = dict(
        关节=[dict(名称="摆", 支点=[-26.0, 0.0, -5.0], 转轴=[0.0, 0.0, 1.0], 带动层=["一", "二", "三"])],
        帧=[dict(摆=18.0 * math.sin(i * math.pi / 8.0)) for i in range(17)],
        隔离=[["一", "二"], ["二", "三"], ["一", "三"]],
    )
    return raw, motion


def guide():
    model, run = example()
    return dict(
        用法=USAGE,
        类型="翼片 / 圆线 / 环 / 珠 / 晶石",
        翼片截面="x、y、z、左半宽、右半宽、半厚、扭转度。正向给出首站正面方向。长度为毫米。",
        组=model,
        曲面排列=placements(),
        悬浮组=floating()[0],
        悬浮动作=floating()[1],
        通道=channel(),
        沿线=chain(),
        环排=radial(),
        柔链动作=lace()[1]["柔链"],
        摆件避让="在摆杆关节上增加避让字段，运行 饰组 --示例 --摆避 查看完整动作",
        随骨摆="饰组 --示例 --随骨摆 --工程。给出原骨角度、摆动层和支点，原骨直接驱动挂座，子摆按相对姿势驱动。",
        随面动作=wrapping()[1]["关节"][0],
        分层=laminate(),
        弧面=bowed()[0],
        动作=dict(run, 帧=run["帧"][:3], 收尾帧=0),
        复验="饰组复验 或 饰组复验 --桌面。网格按零件分点组，按层联动，动态须显式声明隔离层对。",
    )


def command(args, detail=False):
    todo = list(args)
    save = "--工程" in todo
    if save:
        todo.remove("--工程")
    if "--随骨摆" in todo:
        from morpheion_agentkit.orn_branch_plan import example as branch
        from morpheion_agentkit.orn_branch_plan import parse

        check(len(todo) == 2 and todo[-1] == "--随骨摆" and todo[0] != "--随骨摆", USAGE)
        data = branch() if todo[0] == "--示例" else read_recipe(todo[0])
        g, matrices, params, motion = parse(data)
        result = dict(
            分组=g.summary(), 原骨帧数=len(matrices), 随动=params, 摆动=motion, 配方=str(publish(data))
        )
        if detail:
            result["骨轨迹"] = matrices.tolist()
        if save:
            from branch_study import export

            result.update(export(data))
        return result, 0
    if todo == ["--示例", "--摆避"]:
        data, motion = avoidance()
    elif todo == ["--示例", "--柔链"]:
        data, motion = lace()
    elif todo == ["--示例", "--随片"]:
        data, motion = patched()
    elif todo == ["--示例", "--随面"]:
        data, motion = wrapping()
    elif todo == ["--示例", "--环排"]:
        data, motion = radial(), None
    elif todo == ["--示例", "--分层"]:
        data, motion = laminate(), None
    elif todo == ["--示例", "--弧面"]:
        data, motion = bowed()
    elif todo == ["--示例", "--沿线"]:
        data, motion = chain(), None
    elif todo == ["--示例", "--通道"]:
        data, motion = channel(), None
    elif todo == ["--示例", "--悬浮"]:
        data, motion = floating()
    elif todo == ["--示例", "--排列"]:
        data = placements()
        motion = None
    elif todo in (["--示例"], ["--示例", "--动态"]):
        data, motion = example()
        if len(todo) == 1:
            motion = None
    else:
        check(len(todo) == 1 or len(todo) == 3 and todo[1] == "--动态" and todo.count("-") <= 1, USAGE)
        check(
            not (
                {
                    "--示例",
                    "--排列",
                    "--工程",
                    "--悬浮",
                    "--通道",
                    "--沿线",
                    "--分层",
                    "--弧面",
                    "--环排",
                    "--随面",
                    "--随片",
                    "--柔链",
                    "--摆避",
                }
                & set(todo)
            )
            and todo[0] != "--动态"
            and todo[-1] != "--动态",
            USAGE,
        )
        data = read_recipe(todo[0])
        motion = read_recipe(todo[2]) if len(todo) == 3 else None
        check(len(todo) == 1 or type(motion) is dict, "请给出关节与逐帧转角")
    passage = None
    stacked = None
    if type(data) is dict and "原组" in data:
        raw, stacked = stack(data)
    elif type(data) is dict and "线形" in data:
        raw = along(data)
    elif type(data) is dict and "球组" in data:
        raw, passage = route(data)
    else:
        raw = arrange(data) if type(data) is dict and "模板" in data else data
    group = Assembly(raw)
    results = group.summary()
    if detail:
        results["零件"] = {
            p.name: dict(形=p.kind, 层=p.layer, 点数=len(p.points), 保宽比=p.width)
            for p in group.parts.values()
        }
    if motion is not None:
        _, report = animate(group, motion)
        results.update(动态=report, 动态文件=str(publish(motion)))
    results["配方"] = str(publish(raw))
    if stacked is not None:
        results.update(分层记录=stacked, 分层配方=str(publish(data)))
    elif passage is not None:
        results.update(通道=passage, 通道配方=str(publish(data)))
    elif raw is not data and "线形" in data:
        results["沿线配方"] = str(publish(data))
    elif raw is not data:
        results["排列配方"] = str(publish(data))
    if save:
        from orn_study import export

        results.update(export(raw, motion))
    return results, 0
