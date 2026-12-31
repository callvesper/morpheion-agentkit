"""Explicit numeric and cold-open camera occlusion studies."""

from morpheion_agentkit.core import check
from morpheion_agentkit.photo_cover import measure
from morpheion_agentkit.photo_recipe import example as cameras
from station import read_recipe


def square(x0, x1, z0, z1, y):
    return [[[x0, y, z0], [x1, y, z0], [x1, y, z1], [x0, y, z1]], [[0, 1, 2], [0, 2, 3]]]


def example():
    return dict(
        机位=dict(名称="齐平", 中心mm=[0.0, 0.0, 0.0], 角度=[0.0, 0.0], 画宽mm=200.0, 尺寸=[512, 512]),
        分组=dict(
            底板=[square(-80, 80, -75, 75, 80)],
            左片=[square(-80, 10, -75, 75, 19)],
            右片=[square(-10, 80, -75, 75, 19)],
            窗格=[square(-25, 25, -10, 10, -10)],
        ),
        采样长边=400,
    )


def guide():
    return dict(
        用法="遮挡 --示例 或 遮挡 recipe.json，可加 --明细。遮挡复验另验可动试片。",
        参数="画宽、视距、坐标与并列容差用毫米。各组给出一或多个 [三维点表, 从零起三角面]。机位与摄影相同。",
        限制="仅统计指定对象。画内格心，几何按双面不透明处理。请结合实际机位的成图观察。",
        示例=example(),
    )


def command(args, detail):
    check(len(args) == 1, "遮挡需要 --示例 或 JSON 配方")
    doc = example() if args == ["--示例"] else read_recipe(args[0])
    check(
        type(doc) is dict
        and {"机位", "分组"} <= doc.keys() <= {"机位", "分组", "采样长边", "并列容差mm", "裁切mm"},
        "遮挡需要机位和分组",
    )
    r = measure(
        doc["分组"],
        doc["机位"],
        long_side=doc.get("采样长边", 640),
        tolerance=doc.get("并列容差mm", 0.001),
        clip_mm=doc.get("裁切mm"),
    )
    if detail:
        r["输入"] = doc
    return r, 0


def verify():
    from morpheion_agentkit.photo_recipe import recipe
    from photo_study import export

    doc = cameras()
    doc["机位"][1].update(名称="斜叠", 角度=[73, 3], 尺寸=[720, 640])
    plan = recipe(doc)
    a = export(plan)
    b = export(plan)
    report = a["冷开"]["遮挡"]
    check(a["冷开"] == b["冷开"] and b["复用"] and len(report) == 2, "读回遮挡记录变化")
    x, y = report
    check(
        all(z["投影峰差px"] < 0.12 and z["总覆盖格"] > 0 and len(z["分组"]) == 3 for z in report),
        "样件入镜或投影错误",
    )
    check(
        not any(z["被挡格"] for z in x["分组"].values()) and any(z["被挡格"] for z in y["分组"].values()),
        "斜机位没有复现遮挡",
    )
    return dict(
        工程=a["工程"],
        机位记录=report,
        轮廓边=a["冷开"]["轮廓边"],
        复用一致=True,
        范围="三件，正交与斜透视，在摄影样件内对已指定的网格重算",
    )


def desktop():
    import photo_cli

    return photo_cli.desktop()
