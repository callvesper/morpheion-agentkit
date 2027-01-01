"""Shared portrait options for the head generator and non-destructive sculpt."""
import json
from pathlib import Path

from morpheion_core.core import check

GROUPS = ("eyes", "brows", "nose", "mouth")
SIDES = ("ear_left", "ear_right")
EAR_KEYS = ("ear_length", "ear_sharpness", "ear_width", "ear_bend", "ear_elevation",
            "ear_spread", "ear_sweep", "ear_rim", "ear_bowl", "ear_lobe")
EAR_DATA = ("ear_outline", *SIDES, "ear_params")
SWITCHES = ("features", *GROUPS)
DETAIL_FLAGS = {"--" + key.replace("_", "-"): key
                for key in (*SWITCHES, *EAR_KEYS, *EAR_DATA, "ear_preset")}
DETAIL_FLAGS["--ear-type"] = "ear_preset"
STRUCTURE = ("耳展", "耳高", "耳根高", "耳前保形", "耳倾", "耳前顺接")


def catalog():
    from morpheion_core.auricle import EAR_PRESETS, EAR_LIMITS, OUTLINE
    from morpheion_core.json_io import RawReport
    return dict(ear_presets=RawReport(EAR_PRESETS), ear_limits=EAR_LIMITS, ear_outline=OUTLINE,
                units="默认、下限、上限。length/bend 毫米，elevation/spread/sweep 度，其他为系数。",
                outline_help="20 对 [后向mm, 上向mm]，后缘起逆时针，每坐标可调 ±5 mm。--ear-outline 接 JSON 数组或文件。",
                sides="ear_left 为 +X，ear_right 为 -X。给对象或文件，{} 清除单侧覆盖。",
                usage=['generate head --features on --ear-preset elf --ear-length 36 --inspect head --validate',
                       'sculpt D_ID --ear-left {"ear_preset":"airplane"} --inspect ear',
                       'sculpt D_ID --ear-params ears.json --list'])


def _payload(arg):
    def unique(pairs):
        result = dict(pairs)
        check(len(result) == len(pairs), "耳型参数不能重名")
        return result
    if not arg.lstrip().startswith(("{", "[")):
        path = Path(arg)
        check(path.is_file() and path.stat().st_size <= 65536, "耳型请给 JSON 或至多 64 KiB 的 JSON 文件")
        arg = path.read_text()
    return json.loads(arg, object_pairs_hook=unique)


def take_details(flags):
    """Remove only new options, leaving legacy sculpt syntax in order."""
    values, rest = {}, []
    while flags:
        flag = flags.pop(0)
        if flag == "--立耳" and flags[:1] in (["on"], ["off"]):
            key = "ears"
        elif flag in DETAIL_FLAGS:
            key = DETAIL_FLAGS[flag]
        else:
            rest.append(flag)
            continue
        check(flags and not flags[0].startswith("--") and key not in values, "缺值或重复 " + flag)
        arg = flags.pop(0)
        if key in (*SWITCHES, "ears"):
            check(arg in ("on", "off"), flag + " 需要 on 或 off")
            values[key] = arg == "on"
        elif key in EAR_DATA:
            values[key] = _payload(arg)
        else:
            values[key] = float(arg) if key in EAR_KEYS else arg
    flags[:] = rest
    enabled = values.pop("ears", None)
    groups = dict.fromkeys(GROUPS, values.pop("features")) if "features" in values else {}
    groups.update({k: values.pop(k) for k in GROUPS if k in values})
    data = values.pop("ear_params", {})
    check(type(data) is dict and data.keys() <= {*EAR_KEYS, *SIDES, "ear_preset", "ear_outline"},
          "--ear-params 需要耳型对象，用 --list-ears 查看可用键")
    check(not data.keys() & values.keys(), "耳型参数重复 " + "、".join(sorted(data.keys() & values.keys())))
    return groups, enabled, {**data, **values}


def update_ears(shape, changes, enabled, structure, bare):
    from morpheion_core.auricle import parameters
    from morpheion_core.loft import _before_ears
    visible = "立耳" in shape
    check(not (visible and "disabled_ears" in shape), "耳廓状态冲突")
    if bare:
        check(not visible and enabled is None, "已带耳廓或开关重复，请直接调耳型")
        enabled = True
    if enabled is None:
        check(visible or changes or "disabled_ears" in shape, "请先使用 --立耳 或雕刻头面")
        enabled = visible or "disabled_ears" not in shape
    if visible != enabled or "耳高" in structure:
        edits = shape.get("修形", [])
        check(all(_before_ears(e) for e in (edits if isinstance(edits, list) else [edits])),
              "切换耳廓或耳高会改变头侧点号，请先撤回成形点号笔")
    cfg = shape.pop("立耳" if visible else "disabled_ears", {"耳高": 0 if bare else -3.5, "耳前顺接": 1})
    parameters(changes)
    if "ear_preset" in changes:
        cfg = {k: v for k, v in cfg.items() if not k.startswith("ear_")}
    for name, value in changes.items():
        if name in SIDES and not value:
            cfg.pop(name, None)
        elif name in SIDES and "ear_preset" not in value:
            cfg.setdefault(name, {}).update(value)
        else:
            cfg[name] = value
    cfg.update(structure)
    parameters(cfg)
    shape["立耳" if enabled else "disabled_ears"] = cfg


def states(shape, pen):
    from morpheion_core.auricle import side_parameters
    out = dict(ears_enabled="立耳" in shape)
    if pen:
        out["feature_groups"] = {k: k not in pen.get("disabled_features", []) for k in GROUPS}
    cfg = shape.get("立耳", shape.get("disabled_ears"))
    if cfg is not None:
        out["ear_parameters"] = {k: {p: v for p, v in side_parameters(cfg, s).items() if p.startswith("ear_")}
                                 for k, s in zip(SIDES, (1, -1))}
    return out


def generation_details(flags, params, *, extract_only=False):
    """Split detail keys before C++ validates the independent blank parameters."""
    from interface import FLAGS
    from head_controls import LIMITS, PROPORTIONS
    from morpheion_core.json_io import FIELDS
    from recipes import HEAD_OPTIONS

    direct = {"--" + v: k.replace("-", "_") for k, v in FLAGS.items()
              if v in (*LIMITS, *PROPORTIONS, *STRUCTURE) and "--" + k not in HEAD_OPTIONS}
    keys = {**DETAIL_FLAGS, **direct, "--立耳": "ears"}
    for flag, name in keys.items():
        key = FIELDS.get(name, name)
        if key in params:
            value = params.pop(key)
            if name in (*SWITCHES, "ears"):
                check(type(value) is bool, name + " 需要布尔值")
                value = "on" if value else "off"
            elif name in EAR_DATA:
                check(type(value) in (dict, list), name + " 请内嵌对象或数组")
                value = json.dumps(value, ensure_ascii=False)
            elif name != "ear_preset":
                check(type(value) in (float, int), name + " 需要数值")
            flags.extend([flag, str(value)])
    if extract_only:
        return
    rest, edits, face = [], [], False
    while flags:
        flag = flags.pop(0)
        if flag in ("--强度", "--移", "--定"):
            n = 3 if flag == "--移" else 2
            face = True
        elif flag in keys:
            n = int(flag != "--立耳" or flags[:1] in (["on"], ["off"]))
            face |= keys[flag] in SWITCHES or (flag in direct and flag[2:] not in STRUCTURE)
        else:
            rest.append(flag)
            continue
        check(len(flags) >= n and all(not x.startswith("--") for x in flags[:n]), flag + " 缺值")
        edits.extend([flag, *flags[:n]])
        del flags[:n]
    flags[:] = rest
    if not edits:
        return None

    def decorate(raw):
        from sculpt_cli import command, current
        from morpheion_core.atelier import component
        detail = list(edits)
        if face and current(raw) is None:
            detail.insert(0, "头面")
        elif not face and not {"立耳", "disabled_ears"}.intersection(component(raw)["形体"]):
            if "--立耳" not in detail:
                detail.extend(["--立耳", "on"])
        return command(["head", *detail, "--配方"], False, True, input_recipe=raw)[0]
    return decorate
