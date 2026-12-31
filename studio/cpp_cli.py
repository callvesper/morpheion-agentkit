"""Only this explicit CLI command interprets C++ input. Loft recipes are passive data."""

from morpheion_core import json_io as json
from pathlib import Path

from cpp_runner import generate, load_source
from loft_payload import publish
from morpheion_core.atelier import components, samples
from morpheion_core.core import check


def parameters(arg):
    def unique(pairs):
        result = dict(pairs)
        check(len(result) == len(pairs), "参数不能重名")
        return result

    if arg.lstrip().startswith("{"):
        text = arg
    else:
        path = Path(arg)
        check(
            path.is_file() and path.stat().st_size <= 65536,
            "参数请给 JSON 对象或至多 64 KiB 的 JSON 文件",
        )
        text = path.read_text()
    return json.loads(text, object_pairs_hook=unique)


def resume(path, code):
    """Re-use parameter values and portable strokes only. Never run anything from a recipe."""
    from hashlib import sha256
    from loft_payload import MAX_BYTES

    if len(path) == 21 and path.startswith("D") and all(c in "0123456789abcdef" for c in path[1:]):
        from sculpt_cli import recall

        old = recall(path)[0]
    else:
        path = Path(path)
        check(path.is_file() and path.stat().st_size <= MAX_BYTES, "沿用请给已生成的组合配方文件")
        old = json.loads(path.read_bytes())
    check("部件" in old, "沿用需要带名称的完整函数组合")
    parts = {}
    params = sampling = None
    key = sha256(code).hexdigest()
    for spec, mesh, report in samples(old):
        form = spec["形体"].get("函数面")
        check(
            form and form["源摘要"] == key,
            "沿用仅支持同一份源码直接生成的组合。改码或合件后请另行确认材料位置",
        )
        check(params is None or params == form["参数"], "同一组合参数不一致")
        options = form.get("采样", [1, 0.0])
        check(sampling is None or sampling == options, "组合的采样设置不一致")
        sampling = options
        params = form["参数"]
        parts[spec["名称"]] = spec
    return params, parts, sampling


def replay(raw, parts):
    check({p["名称"] for p in components(raw)} == set(parts), "沿用前后生成件名称变化，请单独重建")
    kept = {}
    for item in raw["部件"]:
        name = item["名称"]
        shape = parts[name]["形体"]
        x, y = shape["函数面"], item["形体"]["函数面"]
        check((x["类型"], x["封口"]) == (y["类型"], y["封口"]), name + " 的拓扑类型已变")
        if "立耳" in shape:
            check(x["参数"] == y["参数"], "立耳改大形参数需用结构换坯")
            item["形体"]["立耳"] = shape["立耳"]
        strokes = shape.get("修形", [])
        if not strokes:
            continue
        pens = strokes if isinstance(strokes, list) else [strokes]
        for i, pen in enumerate(pens, 1):
            if "雕刻" in pen:
                check(x["参数"] == y["参数"], f"{name} 第 {i} 笔为定窗雕刻，改大形参数后须重新确认落点")
                continue
            marks = [c["定位"] for c in pen.get("控点", [pen])] + pen.get("保护", [])
            check(
                "网格指纹" not in pen and all(type(p) is dict and set(p) == {"UV"} for p in marks),
                f"{name} 第 {i} 笔绑定旧网格或非 UV 位置，不能自动沿用",
            )
        item["形体"]["修形"] = strokes
        kept[name] = len(pens)
    return kept


def fit(build_case, name, goal, verbose):
    """Solve a single dimension on the final edited cage. Keep the native function as the design model."""
    import numpy as np
    from morpheion_core.atelier import component
    from morpheion_core.loft import build
    from morpheion_core.routes import number

    variable, axis, mm = goal
    axis = axis.upper()
    check(axis in ("X", "Y", "Z"), "定尺寸用参数名、X/Y/Z 和毫米数")
    target = number(float(mm), 1e-5, 200000, "目标尺寸")
    trials = []
    proposal = {}
    compilation = run_time = 0.0
    for _ in range(18):
        raw, meta, table = build_case(proposal)
        compilation += meta["编译或查验秒"]
        run_time += meta["求值秒"]
        check(variable in table, "没有参数 " + variable + "，可调参数有 " + "、".join(table))
        x, default, lo, hi = table[variable]
        spec = component(raw, name)
        mesh = build(spec["形体"])[0]
        span = float(np.ptp(mesh["v"][:, "XYZ".index(axis)]))
        if not trials:
            initial = meta["复用编译"]
            bounds = (lo, hi)
        check(bounds == (lo, hi), "反算过程中参数上下界变化")
        trials.append((x, span - target))
        if abs(span - target) <= 1e-5:
            report = dict(
                部件=spec["名称"],
                轴=axis,
                目标mm=target,
                实测mm=round(span, 8),
                误差mm=round(span - target, 8),
                参数名=variable,
                参数值=x,
                求值次数=len(trials),
                范围="修形后控制网格的轴向全宽，加厚另查求值尺寸",
            )
            if verbose:
                report["参数与尺寸mm"] = [[a, b + target] for a, b in trials]
            meta.update(
                定尺寸=report,
                复用编译=initial,
                编译或查验秒=round(compilation, 4),
                求值秒=round(run_time, 4),
            )
            return raw, meta, table
        # First probe locally, then use a secant. Once bracketed, fall back to bisection
        # if the secant cannot make progress. No interpolation of the geometry itself.
        points = sorted(trials)
        seen = {a for a, b in trials}
        bracket = next(((a, b) for a, b in zip(points, points[1:]) if a[1] * b[1] < 0), None)
        guesses = []
        if bracket:
            (a, fa), (b, fb) = bracket
            root = a - fa * (b - a) / (fb - fa)
            if len(trials) < 5 or min(root - a, b - root) > 0.05 * (b - a):
                guesses.append(root)
            guesses.append((a + b) / 2)
        else:
            (a, fa), *rest = sorted(trials, key=lambda p: abs(p[1]))
            for b, fb in rest:
                if abs(fa - fb) > 1e-12:
                    guesses.append(min(hi, max(lo, a - fa * (b - a) / (fb - fa))))
                    break
            step = min(max(0.05, 0.05 * abs(a)), (hi - lo) / 8)
            guesses.extend([min(hi, a + step), max(lo, a - step), hi, lo])
        nxt = next((v for v in guesses if v not in seen), None)
        if nxt is None:
            break
        proposal = {variable: nxt}
    best, error = min(trials, key=lambda v: abs(v[1]))
    raise ValueError(
        f"定尺寸未收敛，最接近时 {variable}={best:.8g}，{axis} 尺寸 {target + error:.7g} mm。检查参数范围与采样"
    )


def screen_parameters(code, params, density, tolerance, previous, flags, force, verbose, quiet):
    """Test low-cost alternatives in order, keep the first passing cage, evaluate it once on request."""
    from time import perf_counter
    from jaw_check import advisory
    from region_cli import evaluate
    from shape_check import diagnose, failures as failed_readings, gauges
    from station import read_recipe

    checks = flags.pop(0)
    tests = gauges(checks)
    choices = []
    if "--试参" in flags:
        i = flags.index("--试参")
        check(len(flags) > i + 1 and flags[i + 1] != "-", "试参给 JSON 数组或文件")
        choices = read_recipe(flags[i + 1])
        check(
            type(choices) is list
            and 1 <= len(choices) <= 12
            and all(type(c) is dict and c for c in choices),
            "试参给 1–12 组参数改动",
        )
        del flags[i : i + 2]
    check(flags in ([], ["--回装"]), "函数 --形检 只支持单件，可选 --试参 和 --回装")
    attempts = []
    started = perf_counter()
    for overrides in [{}, *choices]:
        raw, meta, _ = generate(
            code, {**params, **overrides}, density, tolerance, force and not attempts
        )
        if previous:
            replay(raw, previous)
        check(len(raw["部件"]) == 1, "形检请用单件函数面")
        spec, mesh, report = next(samples(raw))
        readings = diagnose(mesh["v"], mesh["f"], tests)
        failures = [k for k, v in readings.items() if not v["通过"]]
        row = dict(
            改动=overrides,
            未过=failures,
            复用编译=meta["复用编译"],
            求值秒=meta["求值秒"],
            编译或查验秒=meta["编译或查验秒"],
        )
        if verbose:
            row.update(截线=readings)
        elif failures:
            row.update(超差或缺测=failed_readings(readings))
        row.update(advisory(readings))
        if report["提示"]:
            row["提示"] = report["提示"]
        attempts.append(row)
        if not failures and not report["提示"]:
            break
    result = dict(试算=attempts, 组数=len(tests), 离线秒=round(perf_counter() - started, 3), 启动次数=0)
    if failures or report["提示"]:
        return dict(**result, 保留原稿="给定参数都未通过，检查未过项、保护区和密度"), 2
    if flags:
        p, tri, actual = evaluate(raw, quiet)
        detail = actual["部件"][spec["名称"]]
        actual_result = diagnose(p, tri, tests)
        result.update(advisory(actual_result))
        failed = [k for k, v in actual_result.items() if not v["通过"]]
        result.update(
            回装未过=failed,
            进程=actual["进程"],
            启动次数=actual["启动次数"],
            回位=actual["回位"],
            求值点=detail["求值点"],
            自交对=detail["自交对"],
            回装提示=actual["提示"],
        )
        if failed or actual["提示"]:
            return dict(**result, 保留原稿="离线通过，回装复检未过"), 2
    result.update(函数生成=dict(配方文件=str(publish(raw)), 参数=meta["参数"], 倍率=density))
    return result, 0


def command(args, source, force, verbose, quiet):
    import loft_cli

    check(
        len(args) > 1 and not args[1].startswith("--"), "函数 part.cpp 或 函数 -。用 帮助 函数 查看参数"
    )
    flags = args[2:]

    def take(key, default, parse):
        if key not in flags:
            return default
        n = flags.index(key)
        check(flags.count(key) == 1 and n + 1 < len(flags), "参数缺失或重复 " + key)
        value = parse(flags[n + 1])
        del flags[n : n + 2]
        return value

    params = take("--参数", {}, parameters)
    check(type(params) is dict, "参数应为对象")
    prior = take("--沿用", None, str)
    density = take("--倍率", None, int)
    tolerance = take("--误差", None, float)
    check(args[1] != "-" or "-" not in flags, "源码已从管道读取，请把其余输入改为文件或 JSON")
    code = load_source(args[1])
    options = [1, 0.0]
    if prior:
        previous, parts, options = resume(prior, code)
        params = {**previous, **params}
    if "--形检" in flags:
        tests = take("--形检", None, str)
        return screen_parameters(
            code,
            params,
            options[0] if density is None else density,
            options[1] if tolerance is None else tolerance,
            parts if prior else None,
            [tests, *flags],
            force,
            verbose,
            quiet,
        )
    goal = None
    if "--定尺寸" in flags:
        start = flags.index("--定尺寸")
        check(flags.count("--定尺寸") == 1 and start + 3 < len(flags), "--定尺寸 参数名 X/Y/Z 目标mm")
        goal = flags[start + 1 : start + 4]
        del flags[start : start + 4]

    meta = {}

    def generate_recipe(name, prepare):
        def candidate(overrides):
            raw, info, names = generate(
                code,
                {**params, **overrides},
                options[0] if density is None else density,
                options[1] if tolerance is None else tolerance,
                force and not overrides,
            )
            if prior:
                info["沿用笔数"] = replay(raw, parts)
            return prepare(raw), info, names

        raw, info, names = fit(candidate, name, goal, verbose) if goal else candidate({})
        meta.update(info)
        if verbose:
            meta.update(参数列="当前 默认 下限 上限", 参数表=names)
        else:
            meta.pop("编译标识")
            meta.pop("源摘要")
        return raw

    notes = []

    def inspect(recipe, mode):
        if mode not in (None, "网格", "配方"):
            for spec, mesh, report in samples(recipe):
                notes.extend(spec["名称"] + " " + x for x in report.get("提示", []))
        if mode != "配方":
            meta["配方文件"] = str(publish(recipe))

    out, rc = loft_cli.command(
        ["放样", args[1], *flags], source, verbose, quiet, generated=generate_recipe, inspect=inspect
    )
    if "--配方" in flags:
        return out, rc
    if notes and "--回装" not in flags and "--样件" not in flags:
        meta["提示"] = notes
    if not verbose and ("部件" in out and isinstance(out["部件"], dict)) and "--网格" not in flags:
        for item in out["部件"].values():
            if "函数网格" not in item:
                continue
            for k in ("单位", "函数面摘要", "范围", "最小面mm2"):
                item.pop(k, None)
            if item.get("起始格数") == item["函数网格"].get("格数"):
                item.pop("起始格数", None)
            item["类型"] = item["函数网格"]["类型"]
            if "格数" in item["函数网格"]:
                item["格数"] = item["函数网格"]["格数"]
            del item["函数网格"]
            if not item.get("提示"):
                item.pop("提示", None)
                item.pop("格线抽检", None)
            if item.get("生成采样偏差mm") == 0:
                item.pop("偏差峰UV", None)
            elif "偏差峰UV" in item:
                item["偏差峰UV"] = [round(x, 7) for x in item["偏差峰UV"]]
        # Keep collision evidence, report only the tightest clear pairs by default.
        if "部件间" in out:
            pairs = out.pop("部件间")
            collisions = [p for p in pairs if p["交叉对"]]
            clear = sorted(
                (p for p in pairs if not p["交叉对"]), key=lambda p: p["双向顶点采样最小距离mm"]
            )
            out["组装"] = dict(
                复查对数=len(pairs),
                交叉对数=len(collisions),
                双向顶点采样最近mm=[[*p["部件"], p["双向顶点采样最小距离mm"]] for p in clear[:3]],
            )
            if collisions:
                out["组装"]["交叉示例"] = collisions[:3]
            if "回读" in out:
                out["回读"] = True
    return dict(函数生成=meta, **out), rc or (2 if notes else 0)
