"""Small command language for material-coordinate loft studies. Never mutates input files."""

from morpheion_core.atelier import change, compare_brush, component, probe, samples
from morpheion_core.core import check



def compact(report):
    if isinstance(report.get("修形"), dict):
        report["修形"].pop("截面复测", None)
    if isinstance(report.get("修形"), list):
        for t in report["修形"]:
            if "截面复测" in t:
                t.pop("截面复测")
                continue
            if "目标曲率每mm" in t:
                from morpheion_core.routes import curve_brief

                t.update(curve_brief(t))
                for k in ("原形", "邻域", "试形", "前后复测", "同范围比较"):
                    t.pop(k, None)
            worst = max(t["同边复核"].values(), key=lambda x: x["最大增角度"], default=None)
            t.update(
                定位点=[c["点"] for c in t["控点"]],
                最大吸附mm=max(c["吸附距离mm"] for c in [*t["控点"], *t["保护落点"]]),
                最大增角度=worst["最大增角度"] if worst else None,
                需复看边=worst["最大增角边"]["边"] if worst else None,
            )
            for key in ("控点", "同边复核", "网格指纹", "保护点", "保护落点", "面积倍率", "翻面或垂直"):
                t.pop(key, None)
    return report


def measurement_options(flags):
    options = {}
    for key, convert in (
        ("格数", int),
        ("阈值", float),
        ("参照", str),
        ("上限", int),
        ("角差", float),
        ("曲率差", float),
        ("接续差", float),
    ):
        flag = "--" + key
        if flag in flags:
            i = flags.index(flag)
            check(i + 1 < len(flags), "缺少 " + key)
            options[key] = convert(flags[i + 1])
            del flags[i : i + 2]
    if "--矩阵" in flags:
        flags.remove("--矩阵")
        options["矩阵"] = True
    return options


def command(args, source, verbose, quiet, *, generated=None, inspect=None):
    from station import read_recipe
    from model_input import read_model
    from session_client import study

    check(len(args) >= 2, "放样 JSON/文件/-，用 帮助 放样 查看编辑和出图选项")
    if args[1] == "--快览" and generated is None:
        check(len(args) >= 3 and not args[2].startswith("--"), "loft --quick recipe.json")
        args = [args[0], args[2], args[1], *args[3:]]
    raw = read_model(args[1]) if generated is None else None
    previous = name = focus = mode = None
    shade = None
    naked = False
    exposure_value = fill = None
    views = None
    extras = []
    quick = False
    size = dest = policy = sample_count = None
    edits = []
    flags = args[2:]
    indexed = "--索引" in flags
    if indexed:
        check(
            "--总览" in flags and not verbose and "--分区" not in flags,
            "索引用于放样 --总览，请与明细、分区分开",
        )
        flags.remove("--索引")
    if "--总览" in flags:
        from overview import options as scan_options

        options = scan_options(flags)
        if verbose:
            options.setdefault("剖面", True)
    else:
        options = measurement_options(flags)

    def take(n):
        check(len(flags) >= n, "参数不足 " + flag)
        values = flags[:n]
        del flags[:n]
        return values

    while flags:
        flag = flags.pop(0)
        if flag == "--部件":
            check(name is None, "只选一个部件")
            (name,) = take(1)
        elif flag == "--对照":
            (path,) = take(1)
            check(previous is None and path != "-", "对照只选一份配方文件或 JSON")
            previous = read_model(path)
        elif flag == "--合件":
            (path,) = take(1)
            check(path != "-", "合件指定另一份文件或 JSON")
            extras.append(read_model(path))
        elif flag == "--裸形":
            check(not naked, "裸形参数重复")
            naked = True
        elif flag == "--补光":
            check(fill is None, "补光重复")
            fill=float(take(1)[0])
        elif flag == "--曝光":
            check(exposure_value is None, "曝光重复")
            exposure_value = float(take(1)[0])
        elif flag == "--快览":
            check(not quick, "--quick 重复")
            quick = True
        elif flag == "--定尺寸":
            check(size is None, "--size 重复")
            size = list(map(int, take(2)))
        elif flag == "--输出":
            check(dest is None, "--output 重复")
            from fast_preview import destination
            dest = destination(take(1)[0])
        elif flag == "--渲染设备":
            check(policy is None, "--device 重复")
            policy = take(1)[0]
            check(policy in ("hybrid", "cpu"), "--device hybrid 或 cpu")
        elif flag == "--渲染采样":
            check(sample_count is None, "--samples 重复")
            sample_count = int(take(1)[0])
            check(1 <= sample_count <= 4096, "--samples 范围 1–4096")
        elif flag == "--视角":
            check(views is None, "视角重复")
            views = read_recipe(take(1)[0])
            check(type(views) is list, "视角给 [[偏航,仰角],…]")
        elif flag in ("--原材", "--斑马", "--灰模"):
            check(shade is None, "原材、斑马、灰模三选一")
            shade = flag[2:]
        elif flag == "--定窗":
            check(focus is None, "局部和定窗只能给一个")
            focus = dict(中心与视野=list(map(float, take(4))))
        elif flag == "--局部":
            check(focus is None, "局部只指定一个材料位置")
            focus = list(map(float, take(3)))
        elif flag == "--加笔":
            (path,) = take(1)
            check(path != "-" or args[1] != "-", "一条命令只能读取一次管道")
            edits.append(("加笔", read_recipe(path)))
        elif flag == "--对齐":
            edits.append(("对齐", None))
        elif flag == "--改半径":
            index, r = take(2)
            edits.append(("改半径", (int(index), float(r))))
        elif flag == "--去笔":
            edits.append(("去笔", int(take(1)[0])))
        else:
            check(
                mode is None
                and flag
                in (
                    "--配方",
                    "--网格",
                    "--取点",
                    "--比半径",
                    "--出图",
                    "--样件",
                    "--回装",
                    "--深度",
                    "--连续",
                    "--总览",
                    "--曲率",
                ),
                "请只选一种输出，未识别或重复 " + flag,
            )
            mode = flag[2:]
            if mode == "连续":
                mode = "深度"
                options.update(连续=True, 剖面=verbose)
            if mode in ("深度", "曲率"):
                station, angle, options["半径"] = map(float, take(3))
            if mode == "取点":
                station, angle = map(float, take(2))
            if mode == "比半径":
                index = int(take(1)[0])
                radii = []
                while flags and not flags[0].startswith("--"):
                    radii.append(float(flags.pop(0)))
    if quick:
        check(mode in (None, "出图") and not focus and shade in (None, "灰模")
              and exposure_value is None and fill is None and policy is None and sample_count is None,
              "--quick 仅支持全件预览。材质、灯光、局部机位和采样选项请用 --render")
        from fast_preview import settings
        quick_settings = settings(views, size, shade == "灰模")
        mode = "出图"
    check(quick or (size is None and dest is None), "--size 和 --output 只用于 --quick")
    check((policy is None and sample_count is None) or mode == "出图", "--device 和 --samples 只用于 --render")
    check(not options or mode in ("深度", "曲率", "总览"), "测量选项需要 --深度、--连续、--曲率或 --总览")
    check(
        previous is None or mode in ("出图", "回装", "深度", "曲率", "总览"),
        "--对照 用于出图、测深或回装",
    )
    check(not shade or mode == "出图", "原材、灰模、斑马用于出图")
    check(focus is None or mode == "出图", "--局部 截面 角度 视野mm 用于 --出图")
    check((exposure_value is None and fill is None) or mode == "出图", "曝光和补光只适用于出图")
    check(fill is None or 0<=fill<=2, "补光在0–2之间")
    if isinstance(focus, dict):
        check(views is None or len(views) == 1, "定窗一次只给一个视角")
        focus["观察角"] = views[0] if views is not None else [0, 0]
        views = None
    check(views is None or (mode == "出图" and not focus), "视角用于全件出图或定窗")
    check(not (naked and extras), "请分开合件和裸形")
    check(
        name is None
        or naked
        or edits
        or focus
        or generated is not None
        or mode in ("取点", "比半径", "深度", "曲率", "总览"),
        "--部件 用于编辑、取点、比半径或局部机位。回装保留整个组合",
    )

    from loft_intersections import split
    declarations = []

    def prepare(base):
        base, rules = split(base)
        declarations[:] = rules.values()
        if extras:
            from morpheion_core.atelier import components

            parts = []
            for recipe in [base, *extras]:
                recipe, additional = split(recipe)
                declarations.extend(additional.values())
                components(recipe)
                check("部件" in recipe, "合件需用带部件名的组合配方")
                parts.extend(recipe["部件"])
            base = dict(部件=parts)
        return change(base, name, edits) if edits else base

    raw = generated(name, prepare) if generated is not None else prepare(raw)
    if name is not None:
        component(raw, name)
    if naked:
        raw = component(raw, name)["形体"]
        declarations.clear()
        name = None
    if inspect is not None and mode not in (None, "网格", "配方"):
        inspect(raw, mode)
    if mode == "比半径":
        sweep = compare_brush(component(raw, name)["形体"], index, radii)
        return dict(启动次数=0, **sweep), 0 if any("排除" not in x for x in sweep["试算"]) else 2
    if mode == "取点":
        point = probe(raw, name, station, angle)
        if verbose:
            from morpheion_core.atelier import sections
            from morpheion_core.loft import build

            mesh, _ = build(component(raw, name)["形体"])
            point["等距截线"] = sections(mesh, station, angle)
        return dict(启动次数=0, **point), 0
    if mode in (None, "网格", "配方"):
        parts = {}
        notes = []
        for spec, mesh, report in samples(raw):
            notes.extend(spec["名称"] + " " + x for x in report.get("提示", []))
            if mode == "网格":
                report.update(点mm=mesh["v"].round(8).tolist(), 面=mesh["faces"])
            if not verbose and mode is None:
                compact(report)
            parts[spec["名称"]] = report
        if inspect is not None:
            inspect(raw, mode)
        if mode == "配方":
            check(not notes, "函数面待复核，" + "、".join(notes))
            return dict(raw, allowed_intersections=declarations) if declarations else raw, 0
        result = dict(启动次数=0, **(dict(部件=parts) if "部件" in raw else report))
        if declarations:
            result.update(allowed_intersections=declarations, intersections_checked=False)
        return result, 2 if notes else 0
    if mode == "深度":
        from morpheion_core.routes import depth_options

        mode = dict(部件=name, 截面=station, 角度=angle, 深度=depth_options(options))
    elif mode == "曲率":
        check(set(options) == {"半径"}, "放样测曲率只需截面、角度、半径")
        mode = dict(部件=name, 截面=station, 角度=angle, 曲率=options["半径"])
    elif mode == "总览":
        from morpheion_core.routes import overview_options

        mode = dict(部件=name, 总览=overview_options(options))
    if quick:
        mode = {"quick_preview": quick_settings}
    elif mode == "出图" and any(x is not None for x in (focus, shade, exposure_value, views, fill, policy, sample_count)):
        mode = dict(局部=focus, 部件=name, 着色=shade, 视角=views, 曝光=exposure_value or 0, 补光=fill or 0,
                    render_policy=policy or "hybrid", render_samples=sample_count)
    if declarations:
        raw = dict(raw, allowed_intersections=declarations)
    result, info = study(raw, mode, quiet, previous)
    if quick:
        if dest:
            from fast_preview import export_preview
            export_preview(result, dest)
        return dict(**info, **result), 2 if result.get("提示") or result["clipped"] else 0
    if "总览" in result:
        from overview import report_chart

        for key in ("总览", "原稿"):
            if key in result:
                result[key] = report_chart(
                    result[key],
                    mode["总览"],
                    dict(独立放样=raw if key == "总览" else previous),
                    verbose,
                    indexed,
                )
    if "测量" in result and not verbose and not options.get("矩阵"):
        from morpheion_core.routes import depth_brief, curve_brief

        for k in ("测量", "原稿"):
            if k in result:
                result[k] = (curve_brief if "曲率" in mode else depth_brief)(result[k])
    return dict(**info, **result), 2 if result.get("提示") else 0


def exposure(file):
    """Pair the original-size PNG and its sidecar locally. No filesystem paths go to Blender."""
    from morpheion_core import json_io as json
    import struct
    import sys
    from pathlib import Path

    from storage import sha
    from storage import digest

    if file == "-":
        file = json.load(sys.stdin)["记录"]
    path = Path(file)
    if (
        path.suffix == ".json"
        and path.is_file()
        and not path.is_symlink()
        and not path.with_suffix(".png").is_file()
    ):
        info = json.loads(path.read_text())
        check(
            isinstance(info, dict) and isinstance(info.get("记录"), str),
            "请用原图、同名记录或含记录路径的出图结果",
        )
        path = Path(info["记录"])
    check(path.suffix in (".json", ".png"), "请用放样原始 PNG 或同名 JSON 记录")
    png, record = path.with_suffix(".png"), path.with_suffix(".json")
    check(
        png.is_file() and record.is_file() and not png.is_symlink() and not record.is_symlink(),
        "请保留放样原图与同名记录",
    )
    data = json.loads(record.read_text())
    check(
        type(data) is dict and data.pop("校验", None) == digest(data),
        "样片记录已变化或版本较旧，请重新出图",
    )
    with png.open("rb") as f:
        header = f.read(24)
    check(
        header.startswith(b"\x89PNG\r\n\x1a\n")
        and list(struct.unpack(">II", header[16:])) == data["机位"]["分辨率"]
        and data["sha256"] == sha(png),
        "图片与机位不对应，请使用原尺寸样片",
    )
    return data


def point_command(args, source, quiet, verbose):
    import numpy as np

    from session_client import study
    from morpheion_core.routes import number

    check(len(args) >= 3, "图点 PNG/记录/- X Y [X Y …] [--平移 dx dy 半径mm] [--配方]")
    file, *values = args
    output = "--配方" in values
    if output:
        values.remove("--配方")
    options = measurement_options(values)
    measure = {}
    if "--连续" in values:
        values[values.index("--连续")] = "--深度"
        options.update(连续=True, 剖面=verbose)
    if "--深度" in values:
        from morpheion_core.routes import depth_options

        i = values.index("--深度")
        check(i + 1 < len(values), "--深度 需要半径mm")
        options["半径"] = float(values[i + 1])
        del values[i : i + 2]
        measure["深度"] = depth_options(options)
    check(not options or measure, "测深选项需要 --深度 半径mm")
    shift = None
    if "--平移" in values:
        check(not measure, "图点测深与平移分开执行")
        i = values.index("--平移")
        check(i == len(values) - 4, "--平移 后需要像素增量 dx dy 和半径mm")
        shift = [float(v) for v in values[i + 1 :]]
        for v in shift[:2]:
            number(v, -1e4, 1e4, "像素增量")
        number(shift[2], 0.01, 80, "半径")
        check(shift[0] or shift[1], "请给非零平移")
        values = values[:i]
    check(2 <= len(values) <= 128 and len(values) % 2 == 0, "图点需 1–64 对整数像素")
    pixels = [[int(x), int(y)] for x, y in zip(values[::2], values[1::2])]
    data = exposure(file)
    is_head = data["配方"].get("求值头模") == 41
    check(
        not output or shift or (is_head and len(pixels) == 1 and measure),
        "独立试样配方需给 --平移，头模图配方用单点加 --深度 或 --连续",
    )
    camera = data["机位"]
    w, h = camera["分辨率"]
    check(all(0 <= x < w and 0 <= y < h for x, y in pixels), "图点在原图之外")
    check(not is_head,"只支持独立试样图")
    result,info=study(data["配方"],dict(机位=camera,图点=pixels,**measure),quiet,data["原稿"])
    from morpheion_core.atelier import shape_id
    from loft_intersections import split

    data["配方"], rules = split(data["配方"])
    data["原稿"], _ = split(data["原稿"])
    for hit in result["图点"]:
        if hit["命中"] == "主体":
            src = data["配方" if hit["版本"] == "试形" else "原稿"]
            hit["形体签名"] = shape_id(component(src, hit["部件"])["形体"])
    if shift:
        hits = result["图点"]
        check(
            all(
                p["版本"] == "试形"
                and p["命中"] == "主体"
                and p.get("层") == "外面"
                and p.get("吸附距离mm", 3) <= 2
                for p in hits
            ),
            "只能移动试形外面，避开挂件、回边或超出 2 mm 的落点",
        )
        check(len({(p["列"], p["部件"]) for p in hits}) == 1, "同笔只能移动同视角、同一部件")
        delta = np.asarray(shift[:2]) @ np.asarray(hits[0]["每像素位移mm"])
        check(np.linalg.norm(delta) <= 3, "图移超过 3 mm，请缩小平移量")
        check(all("同移定位" in p for p in hits), "图点未命中完整外侧材料三角面")
        anchors = []
        for p in hits:
            for anchor in p["同移定位"]:
                if anchor not in anchors:
                    anchors.append(anchor)
        pen = dict(
            控点=[dict(定位=a, 位移=delta.round(9).tolist()) for a in anchors],
            半径=shift[2],
            保持前笔=True,
            联立保护=True,
        )
        name = hits[0]["部件"]
        trial = change(data["配方"], name, [("加笔", pen)])
        for spec, mesh, report in samples(trial):
            if spec["名称"] == name:
                from morpheion_core.loft import build

                base, _ = build(component(data["配方"], name)["形体"])
                ids = [q["点"] for q in report["修形"][-1]["控点"]]
                movement = mesh["v"][ids] - base["v"][ids]
                basis = np.asarray(hits[0]["每像素位移mm"])
                reprojection = movement @ basis.T / np.sum(basis**2, axis=1)
                err = float(np.linalg.norm(reprojection - shift[:2], axis=1).max())
                check(err < 0.001, "平移后未能落到指定点")
                log = compact(report)["修形"]
                summary = log[-1]
                summary["需复核笔"] = [i for i, x in enumerate(log, 1) if x.get("提示")]
                summary["同面顶点最大投影误差px"] = round(err, 7)
        if output:
            check(not summary["需复核笔"], "图移触发复核，请先去掉 --配方 查看提示")
            if rules:
                trial["allowed_intersections"] = list(rules.values())
            return trial, 0
        result.update(
            笔=pen,
            试算=summary,
            说明="命中三角面三个顶点等深同移，误差按原机位控制网格计算，重剖分和遮挡需回装复看",
        )
        return dict(**info, **result), 2 if summary["需复核笔"] else 0
    if not verbose:
        for hit in result["图点"]:
            if "深度" in hit and not options.get("矩阵"):
                from morpheion_core.routes import depth_brief

                hit["深度"] = depth_brief(hit["深度"])
            for key in ("每像素位移mm", "同移定位", "控制笼mm", "求值点号", "面法线", "原射线"):
                hit.pop(key, None)
    return dict(**info, **result), 0
