from morpheion_core import json_io as json
import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.routes import number
from morpheion_core.silhouette import against, compare, drawing
from station import read_recipe
from region_cli import independent, evaluate
from morpheion_core.atelier import component
from morpheion_core.loft import build


def fit(views):
    from paint_cli import background
    from storage import atomic

    check(type(views) is dict and set(views) == {"正", "侧"}, "需给正、侧视图")
    images = {}
    for key, view in views.items():
        if type(view) is dict and "图片" in view:
            required = {"图片", "行", "原点px", "像素每mm"}
            check(required <= view.keys() <= required | {"通道", "sha256"}, "图片需给行、原点px、像素每mm")
            check(type(view["图片"]) is str and view["图片"], "请提供明确的 PNG 路径")
            images[key] = dict(view, 图片=str(Path(view["图片"]).absolute()))
    if not images:
        return drawing(views)
    with tempfile.TemporaryDirectory() as tmp:
        request = Path(tmp) / "views.json"
        atomic(request, images)
        background(request, "轮廓")
        spans = json.loads((request.parent / "readback.json").read_bytes())
    calibrated = views.copy()
    for key, spec in images.items():
        calibrated[key] = dict(原点px=spec["原点px"], 像素每mm=spec["像素每mm"], 边界px=spans[key])
    return drawing(calibrated)


def command(args, verbose, quiet):
    check(args, "轮廓 输入 --标尺 rulers.json [--对照 对照配方] [--回装] [--明细]")
    if args[0] == "--拟合":
        check(len(args) == 2, "outline --fit views.json")
        return fit(read_recipe(args[1])), 0
    new, *opts = args
    old = gauges = target = tolerance = None
    live = False
    while opts:
        flag = opts.pop(0)
        if flag == "--对照" and opts and old is None:
            old = opts.pop(0)
        elif flag == "--标尺" and opts and gauges is None:
            gauges = opts.pop(0)
        elif flag == "--目标" and opts and target is None:
            target = opts.pop(0)
        elif flag == "--限差" and opts and tolerance is None:
            tolerance = number(float(opts.pop(0)), 0, 1e6, "边界容差mm")
        elif flag == "--回装" and not live:
            live = True
        else:
            raise ValueError("无效、重复或缺值的轮廓选项 " + flag)
    check((gauges is None) != (target is None), "请用 --rulers 或 --target 指定一种测量方式")
    check(tolerance is None or target is not None, "--tolerance 需配合 --target")
    check([new, old, gauges, target].count("-") <= 1, "管道只能读取一次")
    specs = read_recipe(gauges if target is None else target)
    meta = {}

    def read(s):
        raw = read_recipe(s)
        if isinstance(raw, dict) and set(raw) == {"v", "f"}:
            check(not live, "显式毫米三角网格只支持离线测量")
            return raw["v"], raw["f"], None
        if isinstance(raw, dict) and raw.keys() & {"轮廓", "路径", "截面"} and "部件" not in raw:
            raw = dict(部件=[dict(名称="放样", 形体=raw)])
        else:
            raw = independent(raw)
        part = component(raw)
        check(not part.get("厚度"), "目前仅量单个未加厚的独立曲面")
        if live:
            p, f, info = evaluate(raw, quiet, outline="函数面" not in part["形体"])
            check(info["已开档"] == 0 and info["进程"] == meta.get("进程", info["进程"]), "后台变化")
            meta.update(进程=info["进程"], 已开档=0)
            check(not info["提示"], "求值提示 " + str(info["提示"]))
            return p, f, info.get("原生单位mm")
        mesh, _ = build(part["形体"])
        return mesh["v"], mesh["f"], None

    current = read(new)
    previous = read(old) if old is not None else None
    if target is not None:
        def inspect(mesh):
            p, f, unit = mesh
            return against(p, f, specs, tolerance, verbose, native_unit=unit)

        report = inspect(current)
        result = dict(范围="实际求值" if live else "离线网格", 外形=report, **meta)
        if tolerance is not None:
            result["容差mm"] = tolerance
        if previous is not None:
            result["对照外形"] = inspect(previous)
        missing = any(r["缺测高度mm"] for r in report + result.get("对照外形", []))
        return result, 2 if missing or any(r.get("超限") for r in report) else 0
    report = compare(*current[:2], specs, previous[:2] if previous else None, verbose)
    risk = any(r["缺测行"] or r.get("对照缺测行") or r.get("超限") for r in report)
    return dict(范围="实际求值" if live else "离线网格", 机位=report, **meta), 2 if risk else 0
