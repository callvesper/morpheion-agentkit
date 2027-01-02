"""Short content-bound history for named, non-destructive sculpt edits on one independent surface."""

import copy
from morpheion_core import json_io as json
import re
from pathlib import Path

import numpy as np

from morpheion_core.core import check
from storage import sha
from loft_payload import publish, read
from storage import atomic, digest
from region_cli import evaluate, independent
from session_client import CACHE
from morpheion_core.atelier import change, component
from morpheion_core.auricle import SITES, adjust, parameters
from morpheion_core.loft import build
from morpheion_core.routes import number
from morpheion_core.sculpt import anchor, frame, locked_weight, readings

INDEX = CACHE / "sculpts"
D = Path(__file__).resolve().parent


def revision():
    return digest(
        [
            sha(D / "morpheion_core" / (m + ".py"))
            for m in (
                "sculpt",
                "head_profile",
                "inspect_surface",
                "surface_brush",
                "brush_form",
                "patch_distance",
                "brush_walk",
                "strain",
                "recheck",
                "surface",
                "auricle",
                "continuity",
                "footforms",
                "projection",
                "region",
                "counterpart",
                "core",
                "forms",
                "function_mesh",
                "atelier",
                "loft",
                "routes",
            )
        ]
    )


def record(raw, parent=None):
    data = dict(配方=publish(raw).stem, 上一步=parent, 算法=revision())
    key = "D" + digest(data)[:20]
    check(not INDEX.is_symlink(), "拒绝雕刻索引目录链接")
    INDEX.mkdir(exist_ok=True, parents=True)
    atomic(INDEX / (key + ".json"), data)
    return key


def recall(key):
    check(type(key) is str and re.fullmatch("D[0-9a-f]{20}", key), "无效雕刻码")
    path = INDEX / (key + ".json")
    check(not INDEX.is_symlink() and not path.is_symlink() and path.is_file(), "未找到雕刻码，请重建")
    data = json.loads(path.read_bytes())
    check(key == "D" + digest(data)[:20] and data["算法"] == revision(), "雕刻记录或算法已变，请重建")
    return read(data["配方"]), data["上一步"]


def current(raw):
    shape = component(raw)["形体"]
    check("函数面" in shape, "雕刻限单件独立函数面")
    marks = shape.get("修形", [])
    if not marks:
        return None
    marks = marks if type(marks) is list else [marks]
    last = marks[-1]
    if "立耳" in shape or "disabled_ears" in shape:
        # Only cross the reversible, measured strokes supported by repair_cli.
        for last in reversed(marks):
            check(type(last) is dict, "雕刻修形格式无效")
            if "约束笔" not in last:
                break
    check(type(last) is dict, "雕刻修形格式无效")
    return last if "雕刻" in last else None


def depths(p, tri, pen, mesh=None):
    sites = {}
    if pen:
        for layer in pen["雕刻"]:
            for mirror in range(1 + layer.get("镜像", False)):
                sites[(layer["名称"], bool(mirror))] = anchor(layer, mirror)
    out = {}
    if sites:
        for (label, _), h in readings(p, tri, sites).items():
            out.setdefault(label, []).append(round(h, 7))
    if mesh is not None:
        for chart in mesh["函数网格"].get("耳廓", []):
            for label, i in chart["落点"].items():
                out.setdefault(label, []).append(round(float(p[i, 0] * chart["侧"]), 7))
    return out


def update(pen, ops, initial):
    layers = {x["名称"]: x for x in pen["雕刻"]}
    goals = pen.setdefault("目标深度", {})
    lock = {label: v for label, (flag, v) in ops.items() if flag == "--护片"}
    if lock:
        check("护片" not in pen, "此组已有护片，新增区域请撤回后同时指定")
        pen["护片"] = dict(
            半径=lock, 原强度={k: l.get("强度", 1) for k, l in layers.items()}, 原目标=goals.copy()
        )
    for label, (flag, value) in ops.items():
        check(label in layers, "未知层 " + label + "，用 --列 查看现有名称")
        if flag == "--护片":
            goals.pop(label, None)
            continue
        check(label not in pen.get("护片", {}).get("半径", {}), "该落点已护片，请先撤回 " + label)
        if flag == "--强度":
            check(label not in goals, "该层有目标深度，请先 --释放 " + label)
            layers[label]["强度"] = value
        elif flag == "--释放":
            check(label in goals, "该层未锁定 " + label)
            del goals[label]
        elif flag == "--定":
            goals[label] = value
        elif flag == "--移":
            check("护片" not in pen, "护片锚在原位，移动层前请撤回护片")
            check(label not in goals, "移动落点前需先 --释放 " + label)
            layer = layers[label]

            def shift(v):
                return [round(v[0] + value[0], 7), round(v[1] + value[1], 7), *v[2:]]

            for local in [layer] + ([layer["对侧"]] if "对侧" in layer else []):
                local["落点"] = shift(local["落点"])
                for brush in local["笔"]:
                    if "线" in brush:
                        brush["线"] = [shift(p) for p in brush["线"]]
                    else:
                        brush["中心"] = shift(brush["中心"])
        else:
            goals[label] = [round(z + value, 7) for z in initial[label]]
    if goals:
        # Dynamic labels travel as ordered $named pairs. Equivalent push/set requests
        # must publish the same recipe regardless of the order of CLI arguments.
        pen["目标深度"] = dict(sorted(goals.items()))
    else:
        pen.pop("目标深度", None)


def unmasked(raw):
    prior = copy.deepcopy(raw)
    pen = current(prior)
    lock = pen.pop("护片")
    for layer in pen["雕刻"]:
        layer["强度"] = lock["原强度"][layer["名称"]]
    pen["目标深度"] = lock["原目标"]
    return prior


def window(p, q, tri, pen, ops, initial, radius, verbose, mesh):
    """Compare the same incident triangle pairs in a fixed physical window."""
    from morpheion_core.surface import hinges

    locations = []
    for chart in mesh["函数网格"].get("耳廓", []):
        locations.extend(p[i] for name, i in chart["落点"].items() if ops.get(name, ("",))[0] == "--推")
    for layer in pen["雕刻"]:
        name = layer["名称"]
        if ops.get(name, ("",))[0] != "--推":
            continue
        for i, z in enumerate(initial[name]):
            view, x, y = anchor(layer, i)
            locations.append(np.array([x, y, z]) @ frame(view))
    distance = np.full(len(p), np.inf)
    for site in locations:
        distance = np.minimum(distance, np.linalg.norm(p - site, axis=1))
    result = hinges(p, q, tri, distance, *radius)
    check(set(result) == {"内区", "邻区"}, "同窗缺少内区或邻区，请检查半径和采样")
    if verbose:
        return dict(半径mm=radius, 中心mm=np.round(locations, 6).tolist(), 修前三角划分=result)
    return {k: v["最大增角度"] for k, v in result.items()}


def command(args, verbose, quiet, *, input_recipe=None):
    from head_options import catalog, states, take_details, update_ears
    from head_controls import set_groups
    if args == ["--list-ears"]:
        return catalog(), 0
    from head_controls import LIMITS, POSITIONS, PROPORTIONS, change_features, change_proportions, place_head, transfer
    from jaw_check import advisory
    from shape_check import diagnose, failures, gauges, inspect_features, style_report
    from station import read_recipe

    check(args, "雕刻 独立配方/函数结果/雕刻码 [brush.json] [--推 名称 mm] [--护 名称]")
    src, *flags = args
    check(src.strip(), "雕刻输入为空，请取上次成功的 sculpt_id、resume_sculpt_id 或原始配方")
    style = None
    if "--风格" in flags:
        i = flags.index("--风格")
        check(flags.count("--风格") == 1 and flags[i+1:i+2] == ["stylized"],
              "可用 --style stylized，省略使用默认头面检查")
        style = flags[i+1]
        del flags[i:i+2]
        if "--形检" not in flags:
            flags.extend(["--形检", "头面"])
        check(flags[flags.index("--形检")+1:][:1] == ["头面"], "--style stylized 仅用于 --inspect head")
    if any(flag in ("--区域平滑", "--局部去褶", "--区域重塑") for flag in flags):
        from repair_cli import face_command
        return face_command(src, flags, verbose, quiet, style=style)
    check(args.count("-") <= 1, "管道只能读取一次")
    new = None
    head = False
    pinnae = False
    if flags and not flags[0].startswith("--"):
        brushes = flags.pop(0)
        head = brushes == "头面"
        new = read_recipe(str(D / "samples" / "head-detail.json") if brushes == "头面" else brushes)
        check(type(new) is dict and "雕刻" in new, "请给一组雕刻层或使用头面")
    groups, enabled, ears = take_details(flags)
    ear_change = enabled is not None or bool(ears)
    live = undo = listing = export = reanchor = False
    checks = radius = None
    ops, query = {}, []
    structure = {}
    features = {}
    profile = {}
    target = None
    while flags:
        flag = flags.pop(0)
        if flag == "--回装" and not live:
            live = True
        elif flag == "--重定位" and not reanchor:
            reanchor = True
        elif flag == "--撤" and not undo:
            undo = True
        elif flag == "--列" and not listing:
            listing = True
        elif flag == "--配方" and not export:
            export = True
        elif flag == "--形检" and flags and checks is None:
            inspect_name = flags.pop(0)
            checks = gauges(inspect_name, style=style)
        elif flag == "--同窗" and len(flags) >= 2 and radius is None:
            radius = [number(float(flags.pop(0)), 0.01, 250, "同窗半径") for _ in range(2)]
            check(radius[0] < radius[1], "同窗请先给内半径再给外半径")
        elif flag == "--查" and flags:
            query.append(flags.pop(0))
        elif flag == "--立耳" and not pinnae:
            pinnae = True
        elif (
            flag in ("--耳展", "--耳高", "--耳根高", "--耳前保形", "--耳倾", "--耳前顺接")
            and flag[2:] not in structure
            and flags
        ):
            structure[flag[2:]] = float(flags.pop(0))
        elif flag == "--换坯" and flags and target is None:
            target = flags.pop(0)
        elif flag.startswith("--") and flag[2:] in PROPORTIONS and flag[2:] not in profile and flags:
            profile[flag[2:]] = float(flags.pop(0))
        elif flag.startswith("--") and flag[2:] in LIMITS and flag[2:] not in features and flags:
            features[flag[2:]] = float(flags.pop(0))
        elif flag in ("--推", "--护", "--护片", "--定", "--强度", "--释放", "--移") and flags:
            label = flags.pop(0)
            check(label not in ops, "同层只用一种编辑 " + label)
            value = 0
            if flag not in ("--护", "--释放"):
                check(len(flags) >= 1 + (flag == "--移"), "缺参数 " + flag)
                if flag == "--定":
                    value = json.loads(flags.pop(0))
                elif flag == "--护片":
                    value = number(float(flags.pop(0)), 0.25, 50, "护片半径")
                elif flag == "--移":
                    value = [number(float(flags.pop(0)), -30, 30, "平移") for _ in range(2)]
                else:
                    value = number(float(flags.pop(0)), -12, 12, "推量或强度")
            ops[label] = (flag, value)
        else:
            if flag == "--样件":
                raise ValueError("请在英文 sculpt 命令中指定一次 --sample 或 --export FILE.blend")
            from interface import FLAGS
            option = next(("--" + k for k, v in FLAGS.items() if "--" + v == flag), flag)
            raise ValueError("雕刻选项缺值、未知或重复 " + option)
    editing = bool(ear_change or groups or pinnae or ops or structure or features or profile or target is not None or new is not None)
    check(not undo or not editing, "撤回与编辑分开使用")
    check(
        radius is None or (not export and any(op == "--推" for op, _ in ops.values())),
        "同窗与 --推 一起使用，不与 --配方 同用",
    )
    check(not export or not (live or listing or query or checks is not None), "配方不与求值或查询同时使用")
    if input_recipe is None:
        from model_input import read_sculpt
        raw, key, parent = read_sculpt(src)
    else:
        raw, key, parent = independent(input_recipe), None, None
    if not key:
        current(raw)
    if undo:
        check(parent, "没有上一步可撤回")
        key = parent
        raw, parent = recall(key)
    original = raw
    if new is not None:
        check(type(new) is dict and "雕刻" in new, "需给命名雕刻层配方")
        if head:
            check(not current(raw) or "眼窝" not in {l["名称"] for l in current(raw)["雕刻"]},
                  "已带头面层，请省略 head，直接给微调项或 --features on")
            place_head(component(raw)["形体"], new)
        raw = change(raw, None, [("加笔", new)])
        if head and "disabled_ears" not in component(raw)["形体"]:
            # Fitted to the exposed lobule in the portrait. Other head
            # studies keep the neutral zero-height auricle by default.
            component(raw)["形体"].setdefault("立耳", {"耳高": -3.5, "耳前顺接": 1})
    elif editing:
        raw = copy.deepcopy(raw)
    shape = component(raw)["形体"]
    summary = {}
    if target is not None:
        next_shape = component(independent(read_recipe(target)))["形体"]
        if not key:
            build(shape)
        summary["换坯"] = transfer(shape, next_shape, verbose)
    if pinnae or structure or ear_change:
        update_ears(shape, ears, enabled, structure, pinnae)
    pen = current(raw)
    edits = shape.get("修形", [])
    edits = edits if isinstance(edits, list) else [edits]
    active = next((i for i, item in enumerate(edits) if item is pen), None)
    tail = edits[active + 1:] if active is not None else []
    if reanchor:
        check(key and tail and profile and not (ear_change or groups or structure or target or new or pinnae or export),
              "--reanchor 需要带后续平滑或重塑笔的 D_ID 和头面比例项，不与换坯、调耳或导出同用")
    if editing and tail:
        from head_replay import AnchorFailure, prepare, refusal
        from repair_cli import ReplayFailure, replay_tail
    if groups or profile or features:
        check(pen and ("立耳" in shape or "disabled_ears" in shape), "五官和比例控制需要当前头面雕刻层")
    if groups:
        summary["disabled_features"] = set_groups(pen, groups)
    if profile:
        positions = {k: features.pop(k) for k in POSITIONS if k in features}
        change_proportions(pen, profile, shape, positions=positions)
    if features:
        summary["联动层"] = change_features(pen, features, shape)
    if pen and "head_proportions" in pen:
        summary["head_proportions"] = pen["head_proportions"]
    initial = start = None
    if ops:
        check(pen, "最后一笔没有可调雕刻层，请先添加一组")
        if any(flag in ("--推", "--护") for flag, _ in ops.values()):
            # Read the requested pose including its later strokes. Never let
            # a failed pre-push replay bypass the recoverable rejection path.
            start = copy.deepcopy(raw)
            if tail:
                try:
                    preview, _ = prepare(original, raw, active, reanchor)
                    component(start)["形体"]["修形"][active + 1:] = preview
                    before, _ = build(component(start)["形体"])
                except ValueError as exc:
                    check(not export, str(exc))
                    if not isinstance(exc, AnchorFailure):
                        exc = ReplayFailure(active + 2, str(exc), None)
                    return refusal(exc, key or record(original)), 2
            else:
                before, _ = build(shape)
            initial = depths(before["v"], before["f"], pen, before)
        ear_ops = {k: v for k, v in ops.items() if "立耳" in shape and k in SITES}
        if ear_ops:
            check(initial is not None, "耳部落点用 --推 或 --护")
            adjust(before, shape["立耳"], ear_ops)
        update(pen, {k: v for k, v in ops.items() if k not in ear_ops}, initial)
    if editing and tail:
        base = copy.deepcopy(raw)
        component(base)["形体"]["修形"] = edits[:active + 1]
        try:
            prepared, anchors = prepare(original, raw, active, reanchor)
            replayed, receipts = replay_tail(base, prepared, quiet, verbose, original=original)
            edits[active + 1:] = prepared
            check(replayed == raw, "重放配方与请求不一致")
            for row, info in zip(receipts, anchors, strict=True):
                row.update(info)
            summary["replayed_strokes"] = receipts
        except (ReplayFailure, AnchorFailure) as exc:
            check(not export, str(exc))
            return refusal(exc, key or record(original)), 2
    mesh, report = build(component(raw)["形体"])
    p, tri = mesh["v"], mesh["f"]
    warnings = list(report["提示"])
    log = report.get("修形", [])
    for item in log if type(log) is list else [log]:
        warnings.extend(item.get("提示", []))
    out = dict(点=len(p), 层=len(pen["雕刻"]) if pen else 0, **summary)
    measured_before = None
    if live:
        if start is not None:
            measured_before = evaluate(start, quiet)
            initial = depths(*measured_before[:2], current(start), before)
        p, tri, real = evaluate(raw, quiet)
        if measured_before is not None:
            prev = measured_before[2]
            check(prev["进程"] == real["进程"] and prev["已开档"] == real["已开档"], "雕刻复测更换了后台")
            real["启动次数"] += prev["启动次数"]
        check(len(p) == len(mesh["v"]), "回装材料索引有变化")
        item = next(iter(real["部件"].values()))
        warnings.extend(real["提示"])
        if item["自交对"] or (item["求值边界边数"] and not mesh["topo"]["开口数"]):
            warnings.append("雕刻回装发现自交或新增开口")
        out.update(回装=True, 自交=item["自交对"], 开口边=item["求值边界边数"])
        if verbose:
            out.update(
                进程=real["进程"], 已开档=real["已开档"], 回位=real["回位"], 启动次数=real["启动次数"]
            )
    measured = depths(p, tri, pen, mesh)
    if pen and "护片" in pen:
        if live:
            if measured_before is not None and "护片" not in current(start):
                base, faces, old = measured_before
            else:
                base, faces, old = evaluate(unmasked(raw), quiet)
            check(old["进程"] == real["进程"] and old["已开档"] == real["已开档"], "护片复测更换了后台")
        elif start is not None and "护片" not in current(start):
            base, faces = before["v"], before["f"]
        else:
            prior, _ = build(component(unmasked(raw))["形体"])
            base, faces = prior["v"], prior["f"]
        anchors = {
            (l["名称"], bool(i)): anchor(l, i) for l in pen["雕刻"] for i in range(1 + l.get("镜像", False))
        }
        mask = locked_weight(base, faces, anchors, pen["护片"]["半径"]) == 0
        drift = float(np.linalg.norm(p[mask] - base[mask], axis=1).max())
        out.update(护片点=int(mask.sum()), 护片最大差mm=round(drift, 7))
        if drift > 5.0e-5:
            warnings.append("护片发生移动，请复核网格或范围")
    goals = pen.get("目标深度", {}) if pen else {}
    if goals:
        error = {k: float(np.max(np.abs(np.subtract(measured[k], z)))) for k, z in goals.items()}
        out["目标最大差mm"] = round(max(error.values()), 7)
        warnings.extend(k + "落点误差超出 0.001 mm" for k, v in error.items() if v > 0.001)
    if checks is not None:
        if inspect_name == "头面":
            from portrait_gauge import chin_transition
            out.update(chin_transition(p, tri, shape))
        if inspect_name in ("头面", "耳廓"):
            lines, extra = inspect_features(shape, checks, p, tri, mesh, inspect_name)
            out.update(extra)
        else:
            lines = diagnose(p, tri, checks, shape)
        out.update(形检=len(lines), 未过=[k for k, val in lines.items() if not val["通过"]])
        out.update(advisory(lines))
        out.update(style_report(lines, style))
        if inspect_name == "头面":
            from head_guidance import guidance
            out.update(guidance(shape, lines, style=style, live=live))
        if out["未过"]:
            out["超差或缺测"] = failures(lines)
    if listing:
        out.update(states(shape, pen))
        out["层名"] = [item["名称"] for item in pen["雕刻"]] if pen else []
        if "立耳" in shape:
            from morpheion_core.auricle import landmarks

            out["耳部坐标mm"] = landmarks(p, mesh["函数网格"]["耳廓"])
            out["耳位"] = list(SITES)
            out["立耳"] = parameters(shape["立耳"])
    if ops and initial is not None:
        out["实推mm"] = {
            k: np.round(np.subtract(measured[k], initial[k]), 6).tolist()
            for k, (flag, _) in ops.items()
            if flag in ("--推", "--护")
        }
        for name, values in out["实推mm"].items():
            if max(abs(z - ops[name][1]) for z in values) > 0.001:
                warnings.append(name + "实推偏差超出 0.001 mm")
    if radius:
        origin, faces = measured_before[:2] if live else (before["v"], before["f"])
        out["同窗" if verbose else "同窗最大增角度"] = window(
            origin, p, faces, pen, ops, initial, radius, verbose, mesh
        )
    if query:
        check(all(q in measured for q in query), "未知层，用 --列 查看")
        out["深度mm"] = {k: measured[k] for k in query}
        if "立耳" in shape and set(query).intersection(SITES):
            out["成形点号"] = {
                k: [chart["落点"][k] for chart in mesh["函数网格"]["耳廓"]] for k in query if k in SITES
            }
    if verbose and pen:
        out["分层"] = (log[active] if isinstance(log, list) else log)["分层"]
        out["目标深度"] = goals
        out["累计"] = report["累计"]
    if warnings or out.get("未过"):
        warnings.extend(item["reason"] for item in out.get("head_guidance", ()))
        check(not export, "雕刻待复核，请去掉 --配方 查看原因")
        if key or editing:
            out["resume_sculpt_id"] = key or record(original)
            if head:
                out["retry_argv"] = ["sculpt", out["resume_sculpt_id"], "head", "--inspect", "head"]
            if not style and checks is not None and inspect_name == "头面" and out.get("未过"):
                from shape_check import STYLE_LIMITS
                if set(out["未过"]) <= STYLE_LIMITS.keys():
                    out["style_hint"] = "若设计需要小鼻或平缓唇颏，可用 --style stylized 复测。失败候选未保存。"
        return dict(**out, 提示=warnings, 保留原件=True), 2
    if export:
        return raw, 0
    if editing:
        parent = key or record(original)
        key = None
    out["雕刻码"] = key or record(raw, parent)
    if parent:
        out["上一步"] = parent
    out.update(配方文件=str(publish(raw)))
    return out, 0
