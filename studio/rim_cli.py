"""Compare boundaries with contour points clipped in world space after edge extraction."""

from morpheion_agentkit.core import check
from morpheion_agentkit.photo_profile import trace
from morpheion_agentkit.rim_detail import comparison
from station import read_recipe


def example():
    from cover_cli import square

    # One subject, two shells at different depths. Cutting the region creates
    # false extrema on the far shell. A narrow separate strip blocks one edge.
    return dict(
        机位=dict(名称="双层", 中心mm=[0, 0, 0], 角度=[0, 0], 画宽mm=200.0, 尺寸=[400, 320]),
        分组={
            "双层": [square(-80, 80, -60, 60, 12), square(-34, 34, -48, 48, -17)],
            "斜前条": [square(-41, -26, -22, 22, -33)],
        },
        主体="双层",
        范围mm=[[-48, -50, -75], [48, 50, 75]],
        行px=[42, 102, 160, 218, 280],
    )


def guide():
    return dict(
        用法="轮廓边 --示例 或 轮廓边 recipe.json，可加 --明细。轮廓边 --取样 scene.json 直接读取装配。",
        示例=example(),
        局部="选边给折线px和半宽px，可给侧为左或右。画幅左上为原点，机位可加镜移。用行段px给连续首尾行，错行步距px给整数数组。可加对照分组。",
        取样="用装配、对象和帧替代分组，场景可选。给一个控制的对象、浮点属性、前和后可做同机位对照。",
        坐标="图幅左上起，先选投影转向边和开边，再按行计算交点，最后检验世界毫米测窗。没有原边则不补。",
        范围="主体需共边绕序一致。左右各取离中线最远的一条候选边。所给同屏网格按双面不透明处理。",
    )


def capture(raw):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from blend_job import source, invoke
    from storage import sha, canonical

    path = Path(raw).resolve()
    original = sha(path)
    d = read_recipe(str(path))
    model, fingerprint = source(path.parent / d.pop("装配"))
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        (folder / "input.json").write_text(canonical(d))
        result = invoke(model, "rim_capture.py", folder, "read")
    check(original == sha(path) and fingerprint == sha(model), "测量期间输入发生变化")
    return dict(result, 装配摘要=fingerprint, 配方摘要=original)


def command(args, detail):
    if len(args) == 2 and args[0] == "--取样":
        return capture(args[1]), 0
    check(len(args) == 1, "轮廓边需要 --示例 或 JSON 配方")
    d = example() if args == ["--示例"] else read_recipe(args[0])
    r = measure(d)
    if detail:
        r["输入"] = d
    return r, 0


def measure(d):
    check(
        type(d) is dict
        and {"机位", "分组", "主体"}
        <= d.keys()
        <= {
            "机位",
            "分组",
            "主体",
            "行px",
            "行段px",
            "范围mm",
            "中线px",
            "并列容差mm",
            "裁切mm",
            "选边",
            "读转角",
            "错行步距px",
            "对照分组",
        }
        and ("行px" in d) != ("行段px" in d),
        "需要机位、分组、主体和行px或行段px",
    )
    check(type(d.get("读转角", False)) is bool, "读转角应为布尔值")
    rows = d.get("行px")
    if "行段px" in d:
        span = d["行段px"]
        check(
            type(span) is list
            and len(span) == 2
            and all(type(v) is int for v in span)
            and 0 <= span[0] <= span[1] < span[0] + 256,
            "行段px 给出首末行，最多 256 行",
        )
        rows = list(range(span[0], span[1] + 1))

    def sample(key):
        return trace(
            d[key],
            d["机位"],
            d["主体"],
            rows,
            window=d.get("范围mm"),
            middle=d.get("中线px"),
            tolerance=d.get("并列容差mm", 0.001),
            clip_mm=d.get("裁切mm"),
            guide=d.get("选边"),
            read_turns=d.get("读转角", False) or "对照分组" in d,
            strides=d.get("错行步距px"),
        )

    result = sample("分组")
    if "对照分组" in d:
        check(
            type(d["对照分组"]) is dict and d["分组"].keys() == d["对照分组"].keys(),
            "对照分组须使用相同的对象代号",
        )
        old = sample("对照分组")
        result["对照"] = comparison(old, result)
        result["原逐行"] = old["逐行"]
    return result


def verify():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from blend_job import invoke
    from cover_cli import verify

    result = verify()
    edges = result["轮廓边"]
    check(len(edges) == 2 and all(sum(v["状态计数"].values()) == 14 for v in edges), "两机位行数变化")
    check(
        edges[0]["状态计数"].get("可见", 0) >= 8 and edges[1]["状态计数"].get("同屏遮挡", 0) > 0,
        "未复现遮挡边",
    )
    case, _ = command(["--示例"], False)
    check(case["状态计数"] == dict(可见=5, 同屏遮挡=1, 缺测=4), "测窗截边反例不同")
    with TemporaryDirectory() as tmp:
        shifts = invoke(None, "rim_test.py", Path(tmp), "shift")
    return dict(
        镜移复验px=shifts,
        工程=result["工程"],
        复用一致=result["复用一致"],
        轮廓边=edges,
        截边反例=case["状态计数"],
    )
