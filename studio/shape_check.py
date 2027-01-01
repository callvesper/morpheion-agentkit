"""Read station recipes and apply the same gauges as the installed add-on."""

from morpheion_core import jaw_check
from morpheion_core.core import check
from morpheion_core.shape_check import diagnose, failures, measure, rays, section

__all__ = ["command", "gauges", "check_shape", "inspect_features", "diagnose", "failures", "measure", "rays", "section"]


# Optional design envelope for facial relief only. Units and the upper
# bounds, sampling requirements and structural checks stay unchanged.
STYLE_LIMITS = {
    "鼻尖": ("nose_tip", 1.0),
    "鼻梁": ("nose_bridge", 0.25),
    "颏唇交界": ("lip_chin", 0.0),
}


def style_report(lines, style):
    if not style:
        return {}
    readings = []
    for name, (region, low) in STYLE_LIMITS.items():
        if name in lines:
            row = lines[name]
            readings.append(dict(region=region, readings_mm=row["读数mm"], 通过=row["通过"],
                                 missing=row["缺测线"], minimum_mm=low))
    return dict(inspection_style=style, style_readings=readings)


def gauges(arg, *, style=None):
    check(style is None or (style == "stylized" and arg == "头面"), "--style stylized 仅用于头面形检")
    from station import read_recipe

    if arg == "侧颌":
        return jaw_check.gauges()
    if arg in ("头面", "耳廓"):
        from pathlib import Path

        folder = Path(__file__).resolve().parent / "samples"
        tests = []
        if arg == "头面":
            # The final eight gauges in the legacy portrait file only test relief.
            tests = [s for s in read_recipe(str(folder / "portrait-lines.json")) if "耳" not in s["名称"]]
            tests += read_recipe(str(folder / "features.json"))
            if style:
                for test in tests:
                    if test["名称"] in STYLE_LIMITS:
                        test["上下限"][0] = STYLE_LIMITS[test["名称"]][1]
        ear = read_recipe(str(folder / "ear.json"))
        for side in (1, -1):
            for test in ear:
                angle = 168 if test["量"] in ("背隙", "廓厚", "根接") else 76
                tests.append(
                    dict(
                        **test,
                        方向="X" if side == 1 else "-X",
                        耳区=True,
                        机位=[72 * side, 2, 133, 74, -side * angle, 7],
                    )
                )
                if side < 0:
                    tests[-1]["名称"] = "负X" + test["名称"]
        if arg == "头面":
            tests += jaw_check.gauges()
        return tests
    return read_recipe(arg)


def _feature_state(shape):
    edits = shape.get("修形", [])
    edits = edits if isinstance(edits, list) else [edits]
    pen = next((row for row in reversed(edits) if "雕刻" in row), {})
    disabled = set(pen.get("disabled_features", ()))
    # Keep legacy bare-blank diagnostics: missing pinnae must not look
    # like a successful ear inspection.
    if (pen or "disabled_ears" in shape) and "立耳" not in shape:
        disabled.add("ears")
    return pen, disabled


def head_gauges(shape, tests, points=None, tri=None):
    """Move only built-in sampling windows with their landmarks. Never change the tolerances."""
    from head_controls import inspection_offsets

    pen, disabled = _feature_state(shape)
    profile = pen.get("head_proportions")
    groups = {"eyes": ("上睑沟", "下睑沟"), "nose": ("鼻尖", "鼻梁"),
              "mouth": ("唇缝", "下唇", "颏唇交界")}
    skip = {name for group in disabled for name in groups.get(group, ())}
    tests = [s for s in tests if s["名称"] not in skip and not ("ears" in disabled and s.get("耳区"))]
    offset = inspection_offsets(shape, profile or {})
    if not profile and "立耳" not in shape and not any(offset.values()):
        return tests
    moved = []
    for spec in tests:
        dz = offset.get(spec["名称"], 0)
        if dz and spec["方向"] == "-Y":
            lines = [[x, z + dz, u, v + dz] for x, z, u, v in spec["线"]]
            camera = spec["机位"].copy()
            camera[2] += dz
            spec = dict(spec, 线=lines, 机位=camera)
        if spec["名称"] == "颏尖体量" and points is not None:
            # On a higher free chin the lowest probe can hit the neck instead of
            # the chin. Follow the first continuous front sheet, never the gap.
            import numpy as np
            lines = np.array(spec["线"], float)
            probe = np.repeat(lines[:, None, :2], 17, axis=1)
            probe[:, :, 1] += np.arange(17) * .25
            heights = rays(points, tri, "-Y", probe.reshape(-1, 2)).reshape(len(lines), -1)
            for line, visible in zip(lines, heights > 45):
                if not visible[0] and visible[-1]:
                    first = np.flatnonzero(~visible)[-1] + 1
                    line[1] += first * .25 + .75
            spec = dict(spec, 线=lines.tolist())
        moved.append(spec)
    return moved


def inspect_features(shape, tests, p, tri, mesh, inspect_name, previous=None):
    """Run built-in checks against the same geometry used for sculpt or live inspection."""
    head = inspect_name in ("头面", "head")
    check(head or inspect_name in ("耳廓", "ear"), "需要内置 head 或 ear 形检")
    _, disabled = _feature_state(shape)
    check(head or "ears" not in disabled, "双耳已关闭，开启后再用 inspect FILE ear")
    active = head_gauges(shape, tests, p, tri) if head else tests
    check(active, "所查五官已关闭，请先开启再检查")
    extra = dict(disabled_features=sorted(disabled)) if head and disabled else {}
    if "立耳" not in shape or not any(s.get("耳区") for s in active):
        return diagnose(p, tri, active, shape, previous), extra

    from ear_surface import REGIONS, TURN_LIMITS, inspect_side

    charts = mesh.get("函数网格", {}).get("耳廓", [])
    fields = {"侧", "每环", "根环", "首点", "末点", "接区末点", "盘面首点"}
    check(len(p) == len(mesh["v"]) and charts and len(charts) == 2
          and all(fields <= c.keys() and c["每环"] in TURN_LIMITS for c in charts)
          and charts[0]["每环"] == charts[1]["每环"] and {c["侧"] for c in charts} == {1, -1},
          "耳廓材料索引或左右缝环缺测")
    surface = extra["ear_surface"] = dict(turn_order=list(REGIONS), limits_deg=list(TURN_LIMITS[charts[0]["每环"]]))
    replaced = set()
    for chart in charts:
        label = "left" if chart["侧"] == 1 else "right"
        row = surface[label] = inspect_side(p, tri, chart, shape["立耳"])
        replaced.update(row.get("replaced", ()))
    fixed = [s for s in active if s["名称"] not in replaced]
    rows = diagnose(p, tri, fixed, shape, previous) if fixed else {}
    result = {}
    for spec in active:
        name = spec["名称"]
        if name in rows:
            result[name] = rows[name]
        elif spec["量"] in ("背隙", "廓厚"):
            # The free tip intentionally projects beyond the ordinary 18 mm
            # clearance window. Material probes measure its actual minimum.
            data = surface["left" if spec["方向"] == "X" else "right"]
            metric = "gap_x_mm" if spec["量"] == "背隙" else "rim_thickness_mm"
            values = [data[metric]] if metric in data else []
            result[name] = dict(通过=bool(values) and metric not in data["failed"], 读数mm=values,
                                缺测线=int(not values), 分线=[], method=metric,
                                bounds_mm=[1.2, None] if metric == "gap_x_mm" else [2, 11])
    check(result, "此自定义耳型的固定窗已由耳轮材料测量替代，请用 inspect FILE ear")
    for label, prefix in (("left", ""), ("right", "负X")):
        # Keep the normal 31 built-ins. Reject only the affected feature:
        # a thin outer rim does not imply a broken root or a failed gap.
        for failure in surface[label]["failed"]:
            key = prefix + {"gap_x_mm": "耳背间隙", "rim_thickness_mm": "耳廓厚度"}.get(failure, "耳根连接")
            row = result.setdefault(key, dict(读数mm=[], 缺测线=surface[label]["missing"], 分线=[]))
            row["通过"] = False
            row.setdefault("ear_surface_failed", []).append(failure)
    return result, extra


def blank_parameters(shape):
    form = shape.get("函数面")
    check(isinstance(form, dict) and isinstance(form.get("参数"), dict), "head-blank 需要头坯函数面")
    params = form["参数"]
    check(form.get("类型") == "球面" and params.get("粗模") == params.get("肖像") == 1
          and not params.get("试验") and not shape.get("修形") and "立耳" not in shape,
          "head-blank 只测未雕刻的肖像头坯。加五官后请用 inspect D_ID head")
    return params


def check_shape(path, tests, live, quiet, verbose=False, previous=None, *, head=False, ear=False, blank=False):
    from region_cli import evaluate, independent
    from station import read_recipe
    from morpheion_core.atelier import component
    from morpheion_core.loft import build

    raw = independent(read_recipe(path))
    shape = component(raw)["形体"]
    if blank:
        params = blank_parameters(shape)
    if not live or tests is None or head or ear:
        mesh, _ = build(shape)
    if live:
        points, tri, report = evaluate(raw, quiet)
        part = next(iter(report["部件"].values()))
        check(not part["自交对"] and not report["提示"], "回装有交叉或提示，请先检查原件")
        meta = dict(
            进程=report["进程"],
            已开档=report["已开档"],
            启动次数=report["启动次数"],
            回位=report["回位"],
            回读点数=len(points),
            求值三角面=len(tri),
        )
    else:
        points, tri = mesh["v"], mesh["f"]
        meta = dict(启动次数=0)
    if blank:
        from head_surface import inspect_blank
        return inspect_blank(points, tri, params), meta, raw
    if tests is None:
        from pathlib import Path

        from portrait_gauge import inspect

        ears = mesh.get("函数网格", {}).get("耳廓")
        check(ears and len(ears) == 2 and len(points) == len(mesh["v"]), "脸缘需要已接双耳的肖像头坯")
        reference = read_recipe(str(Path(__file__).resolve().parent / "samples/portrait-reference.json"))
        return inspect(points, tri, reference, ears, verbose), meta, raw
    if head:
        from portrait_gauge import chin_transition
        meta.update(chin_transition(points, tri, shape))
    if head or ear:
        result, extra = inspect_features(shape, tests, points, tri, mesh, "head" if head else "ear", previous)
        meta.update(extra)
        return result, meta, raw
    return diagnose(points, tri, tests, shape, previous), meta, raw


def command(args, verbose, quiet):
    import shlex

    from loft_payload import publish
    from head_guidance import guidance
    from morpheion_core.atelier import component
    from morpheion_core.routes import canonical

    check(len(args) >= 2, "形检 配方/- profiles.json [--对照 原稿] [--查 名称] [--回装]")
    path, task, *flags = args
    old = key = style = None
    live = False
    while flags:
        flag = flags.pop(0)
        if flag == "--回装" and not live:
            live = True
        elif flag == "--风格" and flags and style is None:
            style = flags.pop(0)
        elif flag == "--对照" and flags and old is None:
            old = flags.pop(0)
        elif flag == "--查" and flags and key is None:
            key = flags.pop(0)
        else:
            raise ValueError("未知、缺值或重复的形检选项 " + flag)
    check([path, task, old].count("-") <= 1, "只能从管道读取一份数据")
    check(style is None or task == "头面", "--style stylized 仅用于 inspect D_ID head")
    if task == "head-blank":
        check(key is None, "head-blank 检查两侧完整区域，不支持 --query")
        data, info, raw = check_shape(path, [], live, quiet, verbose, blank=True)
        out = dict(范围="实际求值三角面" if live else "离线三角面", **info,
                   未过=data["failed"], head_blank=data)
        out.update(guidance(component(raw)["形体"], data, blank=True, live=live))
        if data["failed"] and "head_guidance" in out:
            out["提示"] = [item["reason"] for item in out["head_guidance"]]
        if old is not None:
            prior, _, _ = check_shape(old, [], live, quiet, verbose, blank=True)
            out["reference_blank"] = prior
        return out, 2 if data["failed"] else 0
    tests = None if task == "脸缘" else gauges(task, style=style)
    check(tests is not None or key is None, "脸缘用 --明细 查看各行，不支持 --查")
    if key is not None:
        check(type(tests) is list, "请给截线数组")
        tests = [x for x in tests if type(x) is dict and x.get("名称") == key]
        check(len(tests) == 1, "请给唯一的截线名称")
    prior = None
    if old is not None:
        prior, meta, original = check_shape(old, tests, live, quiet, verbose, head=task == "头面", ear=task == "耳廓")
    result, info, raw = check_shape(path, tests, live, quiet, verbose, prior, head=task == "头面", ear=task == "耳廓")
    if prior is not None:
        check(not live or info["进程"] == meta["进程"], "对照切换了后台")
    if tests is None:
        out = dict(范围="肖像估计机位，像素差供比较", **info, **result)
        if prior is not None:
            out.update(原稿=prior)
        return out, 2 if result["未过"] else 0
    bad = [k for k, v in result.items() if not v["通过"]]
    focus = key or (bad[0] if bad else None)
    out = dict(范围="实际求值三角面" if live else "离线三角面", 组数=len(result), 未过=bad, **info)
    if prior is not None and "ear_surface" in meta:
        out["reference_ear_surface"] = meta["ear_surface"]
    out.update(jaw_check.advisory(result))
    out.update(style_report(result, style))
    if task == "头面":
        out.update(guidance(component(raw)["形体"], result, style=style, live=live))
        if bad and "head_guidance" in out:
            out["提示"] = [item["reason"] for item in out["head_guidance"]]
    if verbose:
        out.update(截线=result)
        if prior is not None:
            out.update(原稿=prior)
    elif task in ("耳廓", "头面") and not bad and not key and not prior:
        # All checks ran. Send two paired minima only after a clean
        # result. Failures, individual lines and comparisons stay explicit.
        for label in ("耳背间隙", "耳廓厚度"):
            if label in result and "负X" + label in result:
                out[label + "最小mm"] = [min(result[side + label]["读数mm"]) for side in ("", "负X")]
    else:
        subset = [s for s in tests if s["名称"] in result and (not bad or s["名称"] in bad)]
        jumps = {s["名称"]: result[s["名称"]] for s in subset if s["量"] == jaw_check.KIND}
        if jumps:
            out["侧颌"] = jaw_check.compact(jumps, prior)
        lines = []
        for spec in subset:
            name = spec["名称"]
            if name in jumps:
                continue
            row = result[name]
            line = [name, row.get("method", spec["量"]), row["读数mm"],
                    row.get("bounds_mm", spec["上下限"]), row["缺测线"]]
            if prior:
                old_row = prior.get(name, {})
                line.append(old_row.get("读数mm") if old_row.get("method") == row.get("method") else None)
            lines.append(line)
        if lines:
            out["列"] = "名称 量 读数mm 范围mm 缺测线" + (" 原稿mm" if prior else "")
            out["检查"] = lines
        if key and lines and result[key]["分线"]:
            out["峰位mm"] = [r.get("峰位mm") for r in result[key]["分线"]]
    for s in tests:
        if s["名称"] == focus and "机位" in s:
            frame = s["机位"]
            params = [
                "./cli",
                "放样",
                path if path.startswith("D") and len(path) == 21 else str(publish(raw)),
                "--出图",
                "--灰模",
                "--定窗",
                *map(str, frame[:4]),
                "--视角",
                canonical([frame[4:]]),
            ]
            if prior:
                params += ["--对照", str(publish(original))]
            out["定窗复看"] = shlex.join(params)
    return out, 2 if bad else 0
