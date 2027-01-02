"""Only this explicit CLI command interprets C++ input. Loft recipes are passive data."""

from morpheion_core import json_io as json
from pathlib import Path

from cpp_runner import generate, load_source
from loft_payload import publish
from morpheion_core.atelier import components, samples
from morpheion_core.core import check
from recipes import DETAIL_HELP, EAR_HELP, HEAD_CONTROLS, HEAD_OPTIONS


SAMPLES = Path(__file__).resolve().parent / "samples"


def head_presets():
    return json.loads((SAMPLES / "head-presets.json").read_bytes())


def head_catalog():
    """Describe the built-in blank without compiling code or writing a recipe."""
    from head_fit import help_fields
    return dict(**help_fields(),
        default_preset="oval",
        head_presets=head_presets(),
        head_controls=HEAD_CONTROLS,
        head_options=list(HEAD_OPTIONS),
        feature_controls=DETAIL_HELP,
        ear_controls=EAR_HELP,
        crown_profiles="current 默认。legacy 复现 854aca1 旧颅弧。round、long、heart、chibi 重新生成有变化，--crown-follow 0 仅关横向联动。",
        basis_help="--head-basis 0 肖像，1 颅面。--preset 提供初值。数值选项和 --params 可混用，同名键只给一次。",
        usage="""generate head --preset round --lower-face-height -2 --params '{"chin_width_offset":0.8}' --verbose""",
        下一步="生成时加 --verbose 查当前值、函数默认值和范围。取 recipe_file，先用 inspect FILE head-blank --validate 测裸坯。",
    )


def head_overrides(flags, params):
    """Read direct values into the same internal key space as --params."""
    from math import isfinite

    rest = []
    tokens = iter(flags)
    for flag in tokens:
        if flag not in HEAD_OPTIONS:
            rest.append(flag)
            continue
        name = HEAD_OPTIONS[flag]
        key = json.FIELDS.get(name, name)
        check(key not in params, f"{flag} 与 {name} 指向同一参数，请只指定一次")
        value = next(tokens, None)
        check(value is not None and not value.startswith("--"), f"{flag} 需要数值")
        if name == "crown_profile":
            value = {"current": "1", "legacy": "0"}.get(value, value)
        try:
            amount = float(value)
        except ValueError:
            raise ValueError(f"{flag} 需要数值") from None
        check(isfinite(amount), f"{flag} 需要有限数值")
        params[key] = amount
    return rest


def check_blank(params):
    check(params.get("粗模") == params.get("肖像") == 1 and not params.get("试验"),
          "generate head 只生成 model_blockout=1、portrait=1 的头坯。浮雕或试验请显式给 samples/head.cpp")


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
    from model_input import read_model
    from head_guidance import profile_parameters

    old = read_model(path)
    check("部件" in old, "沿用需要带名称的完整函数组合")
    parts = {}
    params = sampling = None
    key = sha256(code).hexdigest()
    for spec, mesh, report in samples(old):
        form = spec["形体"].get("函数面")
        if form and form["源摘要"] != key:
            migrated = profile_parameters(form, key)
            if migrated is not None:
                spec = dict(spec, 形体=dict(spec["形体"], 函数面=dict(form, 参数=migrated, 源摘要=key)))
                form = spec["形体"]["函数面"]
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
        if "立耳" in shape or "disabled_ears" in shape or shape.get("修形"):
            check(x["参数"].get("head_basis") == y["参数"].get("head_basis"),
                  "不同 head_basis 的材料坐标不同，不能沿用旧雕刻或 UV 落点")
        if "disabled_ears" in shape:
            item["形体"]["disabled_ears"] = shape["disabled_ears"]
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


def head_identity(raw, params):
    """Stable D handle for a validated independent head, including an unsculpted blank."""
    from sculpt_cli import current, record
    from morpheion_core.atelier import component

    shape = component(raw)["形体"]
    return dict(标识=record(raw), crown_profile="current" if params.get("crown_profile", 1) else "legacy",
                has_face_layers=bool(current(raw)), ears_enabled="立耳" in shape)


def screen_parameters(code, params, density, tolerance, previous, flags, force, verbose, quiet, *, head=False, decorate=None, style=None, fitted=None, fit_report=None):
    """Test low-cost alternatives in order, keep the first passing cage, evaluate it once on request."""
    from time import perf_counter
    from jaw_check import advisory
    from region_cli import evaluate
    from shape_check import diagnose, failures as failed_readings, gauges, inspect_features, style_report
    from station import read_recipe

    checks = flags.pop(0)
    blank = checks == "head-blank"
    check(not (blank and decorate), "请先用 --inspect head-blank 测裸坯，加耳或五官后用 --inspect head 或 ear")
    tests = None if blank else gauges(checks, style=style)

    def advice(shape, readings):
        if not head or checks not in ("头面", "head-blank"):
            return {}
        from head_guidance import guidance
        return guidance(shape, readings, blank=blank, style=style, live=bool(flags))

    def inspect(p, tri, shape):
        if blank:
            from head_surface import inspect_blank
            from shape_check import blank_parameters
            readings = inspect_blank(p, tri, blank_parameters(shape))
            return readings, readings["failed"], {}
        extra = {}
        if checks in ("头面", "耳廓"):
            readings, extra = inspect_features(shape, tests, p, tri, mesh, checks)
            extra.update(style_report(readings, style))
        else:
            readings = diagnose(p, tri, tests, shape)
        return readings, [k for k, v in readings.items() if not v["通过"]], extra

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
        candidate = {**params, **overrides}
        if head:
            check_blank(candidate)
        raw, meta, _ = fitted if fitted else generate(code, candidate, density, tolerance, force and not attempts)
        if previous:
            replay(raw, previous)
        if decorate:
            raw = decorate(raw)
        check(len(raw["部件"]) == 1, "形检请用单件函数面")
        spec, mesh, report = next(samples(raw))
        readings, failures, extra = inspect(mesh["v"], mesh["f"], spec["形体"])
        row = dict(
            改动=overrides,
            未过=failures,
            复用编译=meta["复用编译"],
            求值秒=meta["求值秒"],
            编译或查验秒=meta["编译或查验秒"],
        )
        if blank:
            if verbose or failures:
                row.update(head_blank=readings)
        else:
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
    result = dict(试算=attempts, 离线秒=round(perf_counter() - started, 3), 启动次数=0)
    if blank:
        result.update(head_blank=readings, 范围="离线三角面")
    else:
        result.update(组数=len(readings), **extra)
    result.update(advice(spec["形体"], readings))
    if failures or report["提示"]:
        if result.get("head_guidance"):
            result["提示"] = [item["reason"] for item in result["head_guidance"]]
        return dict(**result, 保留原稿="给定参数都未通过，检查未过项、保护区和密度"), 2
    if flags:
        p, tri, actual = evaluate(raw, quiet)
        detail = actual["部件"][spec["名称"]]
        actual_result, failed, extra = inspect(p, tri, spec["形体"])
        result.update(extra)
        result.update(advice(spec["形体"], actual_result))
        if blank:
            result.update(head_blank=actual_result, 范围="实际求值三角面")
            if fit_report is not None:
                from head_fit import confirm
                missed = confirm(fit_report,p,tri)
                if missed:
                    failed = [*failed,*missed]
                    result.update(error_code="HEAD_FIT_EVALUATED_RESIDUAL", recovery="实模尺寸超差，请核对取样倍率和目标")
        else:
            result.update(advisory(actual_result))
        result.update(
            回装未过=failed,
            进程=actual["进程"],
            启动次数=actual["启动次数"],
            回位=actual["回位"],
            求值点=detail["求值点"],
            自交对=detail["自交对"],
            回装提示=actual["提示"],
        )
        if failed or actual["提示"] or detail["自交对"]:
            return dict(**result, 保留原稿="离线通过，回装复检未过"), 2
    result.update(函数生成=dict(配方文件=str(publish(raw)), 参数=meta["参数"], 倍率=density))
    if head:
        result.update(head_identity(raw, meta["参数"]))
    return result, 0


def command(args, source, force, verbose, quiet):
    import loft_cli

    check(
        len(args) > 1 and not args[1].startswith("--"), "函数 part.cpp 或 函数 -。用 帮助 函数 查看参数"
    )
    head = args[1] == "head"
    flags = args[2:]
    if head and "--list-ears" in flags:
        from head_options import catalog
        check(flags == ["--list-ears"] and not force, "generate head --list-ears 单独使用")
        return catalog(), 0
    if head and "--列" in flags:
        check(flags == ["--列"] and not force, "generate head --list 单独使用，不生成模型")
        return head_catalog(), 0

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
    decorate = style = request = fitted = None
    fit_result = {}
    if head:
        from head_options import generation_details
        from head_workflow import flatten
        if params:
            flat, ops = flatten(json.external(params))
            params = {json.FIELDS.get(k, k): v for k, v in flat.items()}
            flags.extend(ops)
        if isinstance(params.get("crown_profile"), str):
            check(params["crown_profile"] in ("legacy", "current"), "crown_profile 需要 legacy 或 current")
            params["crown_profile"] = int(params["crown_profile"] == "current")
        from head_fit import parse
        request = parse(flags, take)
        flags = head_overrides(flags, params)
        decorate = generation_details(flags, params)
        fixed = set(params)
        style = take("--风格", None, str)
        if style is not None:
            check(style == "stylized", "头面风格可用 --style stylized")
            if "--形检" not in flags:
                flags.extend(["--形检", "头面"])
            check(flags[flags.index("--形检")+1:][:1] == ["头面"], "--style stylized 仅用于 --inspect head")
    prior = take("--沿用", None, str)
    density = take("--倍率", None, int)
    tolerance = take("--误差", None, float)
    check(args[1] != "-" or "-" not in flags, "源码已从管道读取，请把其余输入改为文件或 JSON")
    preset = take("--预制", None, str) if head else None
    check(not (prior is not None and preset is not None), "generate head 的 --preset 与 --reuse 不能同时使用")
    code = load_source(SAMPLES / "head.cpp" if head else args[1])
    options = [1, 0.0]
    if prior is not None:
        check(prior.strip(), "--reuse 需要同源配方路径或雕刻码")
        previous, parts, options = resume(prior, code)
        if head:
            check_blank(previous)
        if head and "crown_profile" in params and previous.get("crown_profile") != params["crown_profile"]:
            previous = {k: v for k, v in previous.items() if k != "crown_follow"}
        params = {**previous, **params}
    elif head:
        # With an explicit cranium basis preserve its own neutral dimensions.
        defaults = {"粗模": 1, "肖像": 1}
        if preset is not None or params.get("head_basis", 0) != 1:
            presets = head_presets()
            preset = "oval" if preset is None else preset
            check(preset in presets, "未知 --preset " + preset + "，可选 " + "、".join(presets))
            defaults = presets[preset]
        params = {**defaults, **params}
    if head:
        check_blank(params)
    if request:
        from head_fit import solve
        if prior:
            check(all(not item["形体"].get("修形") and "立耳" not in item["形体"] for item in parts.values()),
                  "--fit 只反求裸坯，--reuse 请给添加五官、耳和笔触前的 D 码")
        sampling = options[0] if density is None else density
        check((options[1] if tolerance is None else tolerance)==0, "截面反求需固定点序，请用 --multiplier 和 --error 0")

        def trial(change):
            return generate(code, {**params, **change}, sampling, 0., force and not change)

        fitted, fit_result = solve(trial, fixed, request, verbose)
        if fitted is None:
            return fit_result, 2
        params = fitted[1]["参数"]
        if not decorate and flags == ["--回装"]:
            flags[:0] = ["--形检","head-blank"]
    if "--形检" in flags:
        tests = take("--形检", None, str)
        output, rc = screen_parameters(
            code,
            params,
            options[0] if density is None else density,
            options[1] if tolerance is None else tolerance,
            parts if prior else None,
            [tests, *flags],
            force,
            verbose,
            quiet,
            head=head, decorate=decorate, style=style, fitted=fitted, fit_report=fit_result.get("head_fit"),
        )
        return {**output, **fit_result}, rc
    goal = None
    if "--定尺寸" in flags:
        start = flags.index("--定尺寸")
        check(flags.count("--定尺寸") == 1 and start + 3 < len(flags), "--定尺寸 参数名 X/Y/Z 目标mm")
        goal = flags[start + 1 : start + 4]
        if head:
            goal[0] = json.FIELDS.get(goal[0], goal[0])
            check(goal[0] not in ("粗模", "肖像", "试验", "head_basis"), "--size 需要连续形体参数")
        del flags[start : start + 4]

    meta = {}

    def generate_recipe(name, prepare):
        def candidate(overrides):
            raw, info, names = fitted if fitted else generate(
                code,
                {**params, **overrides},
                options[0] if density is None else density,
                options[1] if tolerance is None else tolerance,
                force and not overrides,
            )
            if prior:
                info["沿用笔数"] = replay(raw, parts)
            return prepare(decorate(raw) if decorate else raw), info, names

        raw, info, names = fit(candidate, name, goal, verbose) if goal else candidate({})
        meta.update(info)
        if preset is not None:
            meta["head_preset"] = preset
        if verbose:
            meta.update(参数列="当前 默认 下限 上限", 参数表=names)
        else:
            meta.pop("编译标识")
            meta.pop("源摘要")
        return raw

    notes = []
    identity = {}

    def inspect(recipe, mode):
        if mode not in (None, "网格", "配方"):
            for spec, mesh, report in samples(recipe):
                notes.extend(spec["名称"] + " " + x for x in report.get("提示", []))
        if mode != "配方":
            meta["配方文件"] = str(publish(recipe))
            if head and mode != "网格" and len(recipe.get("部件", [])) == 1:
                identity.update(head_identity(recipe, meta["参数"]))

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
    rc = rc or (2 if notes else 0)
    if not rc:
        out.update(identity)
    return dict(函数生成=meta, **fit_result, **out), rc
